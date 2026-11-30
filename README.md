<div align="center">

# RESONANCE

### An agentic Discord soundboard, voice companion, and hardware-style audio deck.

[![Release](https://img.shields.io/badge/version-v1.3.1-10B981?style=for-the-badge)](https://github.com/resonance-agentic-soundboard/resonance/releases)
[![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux%20%7C%20Docker-181A1F?style=for-the-badge)](https://github.com/resonance-agentic-soundboard/resonance)
[![Discord Voice](https://img.shields.io/badge/Discord-DAVE%20E2EE%20Voice-5865F2?style=for-the-badge&logo=discord&logoColor=white)](https://github.com/resonance-agentic-soundboard/bot)
[![Bring Your Own AI](https://img.shields.io/badge/AI-Local%20or%20Cloud%20BYOK-0EA5E9?style=for-the-badge)](https://github.com/resonance-agentic-soundboard/agent)

**Play your soundboard for you—and do it in style, with the bells and whistles you need to survive the apocalypse.**

[Get Started](https://github.com/resonance-agentic-soundboard/resonance#-choose-your-setup) · [Repositories](#-the-resonance-ecosystem) · [Discord Commands](#-discord-controls--commands) · [Releases](https://github.com/resonance-agentic-soundboard/resonance/releases)

</div>

---

## What Is Resonance?

**Resonance is a 100% vibe-coded app that was made with Gemini 4 Hydrogen.**

I woke up one day after ignoring the vibe-coding hype for many, many months (feels like years, tbh) and continued to slop by hand—both for my own satisfaction (coding is an artform to me and I love it, always will), and because I believed machines were shit at it except for some snippets here and there.

Well, last week I thought I'd throw it at a task I don't give a fuck about, but something that I've always wanted to build: a soundboard.

I achieved that task with vibes alone—only this soundboard is slightly different.

It's... agentic. And a bot in Discord.

Now, brace for the slop:

Most soundboards just wait for you to click a button. **Resonance** sits inside your Discord voice channel, listens to the room in real time, and works alongside you—dropping sound effects at the right comedic moment, talking back in character, clipping audio straight from YouTube, streaming your browser tab into VC, and handling reminders or voice-queued messages without getting in your way.

Run it **100% locally** on your own machine or homelab, hook it up to cloud providers, or mix and match both.

---

## What’s Shipped in `v1.3.1`

### 🎛️ Tactile Soundboard + Passive Auto-SFX DJ
* **Zero-Backend MPC Pad Deck:** Instant browser playback via Web Audio API with `IndexedDB` clip storage, custom profiles, categories, faceted tag filtering, keyboard hotkeys, per-clip gain, and `.zip` library import/export.
* **48kHz Discord Audio Mixer:** Relay clips straight into Discord VC in **`CUT`** (interrupt previous SFX) or **`STACK`** (layer simultaneously) mode, synced directly to the bot cache.
* **Passive Auto-SFX DJ Mode:** Let the agent passively monitor VC banter and automatically trigger context-appropriate sound effects from your allowed profiles/categories with configurable cooldowns.
* **Native Discord Channel Soundboard Panel:** Post an interactive button-grid soundboard right inside a Discord text channel—complete with a live **Soundboard Activity Log** thread and moderator `/soundboard-block` / `/soundboard-unblock` controls.

### 🎙️ Live Voice-Interactive Agent (`"Hey Res"`)
* **DAVE E2EE Voice Receive & Barge-In:** Receives per-speaker Discord voice streams (`discord-ext-voice-recv` + `davey`), applies low-latency RMS voice-activity detection with pre-roll buffering, and stops speaking immediately if you interrupt it.
* **Natural Text Chat (`@Res` / `hey res`):** Allowlist channels with `/chat-channel` so members can tag `@Res`, reply to it, or use wake phrases in text chat with full tool access (web search, soundboard triggers, reminders, and VC announcements).
* **Character Personas & Live Sync:** Switch personas via `/character`, voice command, or the UI—automatically updating system traits, speech quirks, wake/sleep phrases, paired model settings, **Discord bot nickname & avatar**, and webhook identity with optional sign-off/arrival handoffs.
* **Memory & Live Context:** Per-user + ambient VC SQLite conversation history, NTP-synced local clock awareness, live DuckDuckGo web search, and a built-in **Prompt Sandbox** for testing turns before taking them live.

### 🔔 Reminders, Join Greetings & Server Shenanigans
* **Voice & Context-Menu Reminders:** Ask in voice to set, list, or cancel one-shot or recurring reminders—or right-click any Discord message (**Apps → Remind About This**) to ping specific members or roles by replying directly to that message when due.
* **Silent Join Greetings (`/gratification`):** Quietly queue a spoken message (via slash command, voice, or text) that Resonance delivers out loud the next time that user joins VC.
* **Instant VC Callouts (`/urgent`):** Tell someone currently sitting in Resonance's voice channel something right away from text or slash command.
* **Multi-User Transcript Mirror & Role Sync:** Mirror live VC speech and agent replies to a text channel via webhooks under each speaker's Discord name and avatar, plus automatic VC role sync (e.g. granting `@Chatting` when members enter `Chat`).

### 🎬 In-App Clipping & Browser Audio Streaming
* **Videology Media Extractor:** Paste a YouTube or public media URL, probe metadata, slice exact start/end clip ranges (`MP3`/`MP4`) via `yt-dlp` + `ffmpeg`, cache by canonical ID, and import straight into your Soundboard—with on-demand Deno JS runtime fetching when needed.
* **Browser Audio Redirect (`STREAM`):** Click **STREAM** in the top bar to capture any browser tab, mic, or system audio (`getDisplayMedia`) and pipe it live over WebSocket into Discord VC.

### 🧠 Bring Your Own Models & Keys (Local or Cloud)
* **LLMs:** OpenAI, **Ollama** (local), and any OpenAI-compatible endpoint (LM Studio, Groq, OpenRouter, vLLM).
* **Speech-to-Text:** Local **`faster-whisper`** (`cpu` / `cuda`) or OpenAI (`gpt-4o-mini-transcribe` / Whisper).
* **Text-to-Speech:** **Edge TTS** (free neural voices), **OpenAI TTS** (`tts-1`, `tts-1-hd`, `gpt-4o-mini-tts`), **Google Gemini TTS** (`gemini-2.5` / `gemini-3.8` with Paid streaming & Free paced tiers), Browser `speechSynthesis`, or Disabled.
* **Unified API Key Vault:** Swap providers, keys, and reusable **Model Profiles** live from the UI—zero `.env` editing required.

### 🖥️ Unified Hardware Control Shell & Cross-Platform Packaging
* **Single-Port Gateway (`:8440`):** Wraps Soundboard, Videology, Agent, and Bot Gateway behind one interface with live stack telemetry, a Master Gain rotary dial, `WAKE`/`SLEEP` & `STREAM` hardware switches, **6 synced UI themes** + live palette pickers, and a **Local Stack / Remote Server** switcher.
* **Ships Three Ways:**
  * **Desktop App (`Resonance`):** Native WebView window, system tray (Windows/Linux) or native Dock & menu bar (macOS), bundled `ffmpeg` + `libopus`, and persistent rotating logs.
  * **Headless CLI (`resonance-server`):** Single standalone binary with color-tagged `[BOT]` / `[AGENT]` / `[VIDEOLOGY]` / `[SHELL]` terminal output.
  * **Docker Compose:** Multi-container stack with automatic self-signed SAN HTTPS certificates (`TLS_HOSTS`) for LAN access and Secure Context browser streaming, plus a containerized `--profile test` runner.

---

## 🧩 The Resonance Ecosystem

Resonance is organized as a superproject coordinating four focused module repositories:

| Repository | Port | Role |
| --- | --- | --- |
| [**`resonance`**](https://github.com/resonance-agentic-soundboard/resonance) | `:8440` | Superproject, Unified Hardware Shell, single-port `/proxy/*` gateway, `resonance-server` CLI, Desktop App runtime, Docker Compose, and cross-platform CI/CD packaging. |
| [**`soundboard`**](https://github.com/resonance-agentic-soundboard/soundboard) | *Static* | Portable, offline-capable Web Audio + IndexedDB MPC soundboard UI with ZIP import/export, hotkeys, profiles, and Bot Relay sync. |
| [**`bot`**](https://github.com/resonance-agentic-soundboard/bot) | `:8443` | Discord Gateway, DAVE E2EE voice receive, 48kHz PCM `CUT`/`STACK` mixer, Browser Audio WebSocket bridge, native Soundboard panel, VC role sync, webhooks, and slash commands. |
| [**`agent`**](https://github.com/resonance-agentic-soundboard/agent) | `:8444` | Voice Ear pipeline (RMS VAD + wake/sleep + barge-in), STT/LLM/TTS adapter registry, SQLite memory, reminders, gratifications, character/model profiles, web search, and Auto-SFX DJ. |
| [**`videology`**](https://github.com/resonance-agentic-soundboard/videology) | `:8445` | Standalone `yt-dlp` + `ffmpeg` media probing and clip-trimming microservice with SSRF checks, canonical disk cache, and live SSE progress logs. |

---

## 🚀 Quick Start

### Option 1 — Desktop App or Headless CLI (Prebuilt Releases)
Download the latest package for **Windows (`x64`)**, **macOS (`arm64` Apple Silicon / `x64` Intel)**, or **Linux (`amd64` `.deb` / `.tar.gz`)** from [**Releases**](https://github.com/resonance-agentic-soundboard/resonance/releases).  
Launch **Resonance**, paste your Discord Bot Token into **BOT GATEWAY**, add any AI keys (or point to local Ollama) in **AGENT → API Keys**, and run `/join` in Discord.

### Option 2 — Docker Compose (Self-Hosting / Homelab / Proxmox LXC)
```bash
git clone --recurse-submodules https://github.com/resonance-agentic-soundboard/resonance.git
cd resonance
cp .env.example .env
# Optional: set DISCORD_TOKEN and TLS_HOSTS=<your-lan-ip> in .env
docker compose up -d --build
```
Open **`https://localhost:8440`** (or `https://<your-lan-ip>:8440`) and accept the self-signed certificate once to enable HTTPS features like **Browser Audio Redirect**.

### Option 3 — Run Tests Without Host Build Tools
```bash
docker compose --profile test run --rm --build test-runner
```

---

## 🎮 Discord Controls & Commands

| Command / Trigger | What It Does |
| --- | --- |
| `/join` · `/leave` · `/status` | Summon/dismiss Resonance in your VC or inspect live DAVE E2EE, RTP pipeline, and sound cache stats. |
| `/mute` · `/listen` | Pause or resume voice transcription while keeping reminders, join greetings, and soundboard SFX active. |
| `/character [name]` | Browse or switch active character & voice (with autocomplete and cooldown protection). |
| `/gratification <target> <message>` | Silently queue a spoken greeting delivered the next time that member joins VC. |
| `/urgent <request>` | Have Resonance speak a message immediately to someone currently in its voice channel. |
| `/chat-channel` | Allow, remove, or list channels where `@Res`, replies, and `hey res` text chat are active. |
| `/soundboard-block` · `/soundboard-unblock` | Moderator controls for restricting access to the Discord channel Soundboard panel. |
| **Apps → Remind About This** | Right-click any Discord message to schedule a reminder for members or roles that replies to it when due. |
| **Voice:** *"Hey Res…"* / *"Shut up Res"* | Wake the agent in VC, ask for clips, reminders, web lookups, or persona switches, and dismiss it anytime. |

---

## ⚠️ Heads Up & Origin

* **Built for private servers & friends:** Resonance was designed for personal friend servers and trusted self-hosted environments. If you intend to run it in large public or untrusted community servers, audit permissions, rate limits, and channel allowlists to fit your threat model.
* **How it was made:** Engineered & designed by [**j05hau**](https://github.com/j05hau) in collaboration with **Gemini 4 Hydrogen**—100% vibe-coded from a scratch soundboard itch into a full cross-platform voice companion.
