# Resonance

## Yo

**Resonance is a 100% vibe-coded app that was made with Gemini 4 Hydrogen.**

I woke up one day after ignoring the vibe-coding hype for many, many months (feels like years, tbh) and continued to slop by hand—both for my own satisfaction (coding is an artform to me and I love it, always will), and because I believed machines were shit at it except for some snippets here and there.

Well, last week I thought I'd throw it at a task I don't give a fuck about, but something that I've always wanted to build: a soundboard.

I achieved that task with vibes alone—only this soundboard is slightly different.

It's... agentic. And a bot in Discord.

> **Heads up:** I would strongly suggest you **don't** run this in public or community servers without a bit of modification and hardening yourself.

What this means is it can contextualise your current voice chat locally on your device or on the cloud, and play your soundboard in the background. A silly little novelty, but one with half-decent reuse value nonetheless.

On top of the agentic soundboard, you have:

* **Voice-Interactive Agent:** An agent you can talk to directly in Discord VC with you (complete with voice and UI controls to wake, sleep, mute/interrupt speech, and more).
* **In-App Video & SFX Extraction:** Extract and trim audio clips directly from YouTube URLs within the app.
* **Voice-Activated Reminders:** Set reminders with your voice that notify you directly in Discord VC and/or in a text channel of your choice.
* **Multi-User Transcription Webhook:** Live VC speech mirrored into a Discord text channel under each speaker's Discord display name and avatar so you can see what the agent is hearing and responding to.
* **Server Shenanigans:** Fun commands like `/gratification` that let you leave messages for others on the server.
* **Character & Model Profiles:** Switch personas and model setups on the fly via command, voice, or the UI, with soundboard profile/category anchoring.
* **Unified API Key Vault:** A built-in key store for swapping between providers (OpenAI, Google, Ollama, custom endpoints, etc.) across modules.
* **Browser Audio Redirect:** Stream a browser tab or system audio directly into Discord VC from the Shell header bar.
* **And so much more.**

This app seeks to do not much else than this. It is not another general-purpose Discord bot. Its purpose is narrow and clear:

**Play your soundboard for you and do it in style, with the bells and whistles you need to survive the apocalypse.**

---

## Architecture Overview

Resonance is split into a minimalist parent web shell / single-port gateway that wraps independent microservices (alongside a portable zero-backend soundboard UI):

| Service | Default Port | Role |
| --- | --- | --- |
| **Resonance Shell (`web/` / `resonance/`)** | `:8440` | Unified workspace wrapper, theme/endpoint broadcaster, and single-port `/proxy/{bot,agent,videology}` gateway mounting Soundboard, Videology, Agent, and Bot Gateway UIs. |
| **Soundboard (`modules/soundboard`)** | *Static* | Portable, offline-capable Web Audio + IndexedDB soundboard UI (works standalone or relayed to Discord via `/proxy/bot` or direct URL). |
| **Discord Bot (`modules/bot`)** | `:8443` | Discord gateway, DAVE E2EE voice receive, 48kHz PCM audio mixer (`CUT` / `STACK`), Browser Audio WebSocket bridge (`/ws/audio-in`), VC role sync, slash commands, and webhook delivery. |
| **Resonance Agent (`modules/agent`)** | `:8444` | Platform-agnostic AI brain handling Silero VAD, STT (`openai` / local `faster-whisper`), LLM adapters (`openai`, `ollama`, OpenAI-compatible), per-user SQLite memory, reminders, TTS (`edge`, `openai`, `google`, `browser`), and Auto-SFX DJ mode. |
| **Videology (`modules/videology`)** | `:8445` | Standalone `yt-dlp` + FFmpeg media extraction service with canonical ID caching, clip range slicing, SSE logs, and on-demand Deno JS runtime fetching. |

---

## Choose Your Setup

You can run Resonance in whichever format fits your setup:

| Distribution | Best For | What's Included |
| --- | --- | --- |
| **Desktop App (`Resonance`)** | Local interactive use | Native WebView window, system tray, bundled FFmpeg + `libopus`, zero-`.env` first launch, and a **Local Stack / Remote Server** switcher in the Settings Drawer (`--remote <url>`). |
| **Headless CLI (`resonance-server`)** | Always-on hosts & terminals | Single standalone binary (or `python -m resonance`) with prefixed `[BOT]` / `[AGENT]` / `[VIDEOLOGY]` / `[SHELL]` terminal logs and a single-port `:8440` HTTP/WS gateway. |
| **Docker Compose** | Servers, LAN/LXC & contributors | Multi-container stack (`web` over HTTPS `:8440`, `bot`, `agent`, `videology`) plus a `--profile test` container (`test-runner`) for running tests without local build tools. |

---

## Prerequisites

* **Option A — Desktop App / Headless CLI Binary:** Download a prebuilt package from GitHub Releases for Windows (`.zip` portable / `-setup.exe`), macOS (`arm64` / `x64` `.dmg`), or Linux (`.deb` / `.tar.gz`). FFmpeg and `libopus` are bundled for Desktop/CLI builds (on Linux desktop builds, WebKitGTK / AppIndicator system libs are declared by the `.deb`).
* **Option B — Docker & Docker Compose:**
  * **Windows & macOS:** Install [Docker Desktop](https://www.docker.com/products/docker-desktop/).
  * **Linux:** Install Docker Engine and the Docker Compose plugin.
* **Option C — Running or Building From Python Source:** Python 3.12+, `ffmpeg`, `ffprobe`, and `libopus` (`requirements-server.txt` for CLI/services, `requirements-desktop.txt` + `pyinstaller` for Desktop & packaging).

---

## 1. Discord Bot Setup & Invite

Before booting the stack (or right after opening the Desktop App), create your bot application in Discord:

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications) and click **New Application**.
2. Open the **Bot** tab:
   * Click **Reset Token** and copy the token—this goes into `DISCORD_TOKEN` in `.env` (or paste it directly in **BOT GATEWAY → Bot Settings & Configuration** in the UI without touching `.env`).
   * Under **Privileged Gateway Intents**, enable **Server Members Intent** for full-roster `/gratification` matching and VC role sync (the bot still connects with a fallback if disabled, but member lookups will be limited).
3. Open **OAuth2 → URL Generator**:
   * **Scopes:** Check `bot` and `applications.commands`.
   * **Bot Permissions:** Check **View Channels**, **Send Messages**, **Embed Links**, **Connect**, **Speak**, **Use Voice Activity**, **Change Nickname**, and **Manage Roles** (Permission Integer: `372263936`).
4. Copy the **Generated URL**, open it in your browser, and invite the bot to your Discord server. *(Once your token is saved, the **BOT GATEWAY** tab can also auto-generate this invite link for you.)*
5. **Server ID (`DISCORD_GUILD_ID`) is optional:** Leave it blank for automatic server detection on join in single-server setups, or enable **Developer Mode** in Discord (*User Settings → Advanced*), right-click your server icon → **Copy Server ID**, and set `DISCORD_GUILD_ID` for explicit multi-server targeting.

---

## 2. Running Resonance

### Option A: Desktop App (`Resonance`)

1. Download the release package for your OS (or build it from source via **Building Standalone Binaries** below):
   * **Windows:** `Resonance-<ver>-windows-x64-portable.zip` (extract anywhere; includes `.portable` so data stays in `./data`) or `Resonance-<ver>-windows-x64-setup.exe`.
   * **macOS:** `Resonance-<ver>-macos-arm64.dmg` (Apple Silicon) or `Resonance-<ver>-macos-x64.dmg` (Intel).
   * **Linux:** `resonance_<ver>_amd64.deb` or `Resonance-<ver>-linux-x64-portable.tar.gz`.
2. Launch **Resonance**. No `.env` file is required on first launch:
   * Open **BOT GATEWAY → Bot Settings & Configuration**, paste your Discord Bot Token, and click **Save & Connect**.
   * Open **AGENT → API Keys** to add your OpenAI / Google / custom keys (or point to local Ollama).
   * Open the **Settings Drawer → Execution Mode** at any time to switch between **Local Stack** and **Remote Server** (pointing the Desktop shell at a headless `resonance-server` or Docker host on `:8440`).

> **Unsigned Desktop Builds:** Release packages are currently unsigned. On Windows, SmartScreen may prompt on first run; on macOS, clear the quarantine attribute if Gatekeeper blocks the app (`xattr -dr com.apple.quarantine /Applications/Resonance.app`). Every release includes `SHA256SUMS.txt` for verifying downloads.

---

### Option B: Headless CLI Server (`resonance-server`)

Run the full stack in a single terminal with timestamped prefixed logs and a unified `:8440` gateway:

```bash
# Using the compiled binary
./resonance-server --data-dir ./data

# Or directly from a Python environment
pip install -r requirements-server.txt
python -m resonance --data-dir ./data
```

Common flags:
* `--host 0.0.0.0 --port 8440` — Bind address and unified Web Shell port (clients only need access to `:8440`).
* `--bot-port 8443` / `--agent-port 8444` / `--videology-port 8445` — Override internal worker ports.
* `--env-file /path/to/.env` — Optional environment config (`DISCORD_TOKEN`, `OPENAI_API_KEY`, etc.).
* `--no-bot` / `--no-agent` / `--no-videology` — Disable individual worker services.
* `--no-color` — Disable ANSI color tags in terminal logs.
* `--open-browser` — Launch the Web Shell automatically once ready.

Open `http://127.0.0.1:8440` (or `http://<host>:8440`) in your browser.

---

### Option C: Docker Compose (Clone & Configure `.env`)

Clone the repository (including its four submodules) and create your `.env` file from the template:

```bash
git clone --recurse-submodules https://github.com/resonance-agentic-soundboard/resonance.git
cd resonance
cp .env.example .env
```

> **Note:** `.gitmodules` uses relative sibling URLs (`../bot.git`, `../soundboard.git`, `../agent.git`, `../videology.git`), so forks or mirrors with matching sibling repositories work out of the box. If your remotes change, run `git submodule sync --recursive`.

Open `.env` and fill in any values you want pre-configured (everything in `.env` is optional if you prefer configuring tokens and keys through the UI, though `DISCORD_TOKEN` and `TLS_HOSTS` are convenient for headless Docker setups):

#### Core Discord & Provider Keys

| Variable | Description |
| --- | --- |
| `DISCORD_TOKEN` | Your bot token from the Discord Developer Portal (takes precedence over UI-saved token if set). |
| `DISCORD_GUILD_ID` | Optional Discord Server ID. Leave blank to auto-detect the server on join. |
| `DISCORD_BOT_INVITE_URL` | Optional custom OAuth2 invite URL override. |
| `OPENAI_API_KEY` | OpenAI API key (used if OpenAI is selected for LLM, TTS, or STT). |
| `GOOGLE_API_KEY` | Google API key (used if Gemini is selected for TTS; also configurable in **AGENT → API Keys**). |
| `CUSTOM_API_KEY` | Optional API key for custom OpenAI-compatible endpoints (LM Studio, Groq, OpenRouter, vLLM, etc.). |

#### Networking, Ports, Data & TLS

| Variable | Description |
| --- | --- |
| `WEB_PORT` / `BOT_PORT` / `AGENT_PORT` / `VIDEOLOGY_PORT` | Host ports for the services (defaults to `8440`, `8443`, `8444`, and `8445`). |
| `DATA_DIR` | Persistent data directory (`./data` in CLI mode; Docker Compose mounts `./data/{bot,agent,videology}` to `/app/data`). |
| `BOT_BASE_URL` | URL the Agent uses to reach the Bot. Docker Compose sets `http://bot:8443` inside the `agent` container; local CLI/Desktop sets `http://127.0.0.1:8443`; standalone default is `http://host.docker.internal:8443`. |
| `API_KEY` & `BOT_API_KEY` | Optional shared `X-API-Key` secret to lock down the Bot's HTTP API. Leave blank on a trusted LAN, or set both to the exact same string. |
| `TLS_HOSTS` | Comma-separated LAN IPs or hostnames (e.g. `192.168.1.50,resonance.local`) embedded into the `web` container's self-signed TLS SAN certificate. |
| `TLS_CERT_DAYS` | Self-signed certificate validity in days (default: `825`). |
| `TZ` | Your local timezone (e.g. `America/New_York`, defaults to `UTC`) for accurate voice reminders and clock context. |

#### Webhooks, Audio, Agent & Videology Defaults

| Variable | Description |
| --- | --- |
| `DISCORD_WEBHOOK_URL` | Discord channel webhook URL for live multi-user VC speech and agent reply transcripts. |
| `REMINDER_WEBHOOK_URL` | Discord channel webhook URL for reminder notifications when away from VC. |
| `REMINDER_MENTION_USER` | Set to `true` (default) to ping the user when a webhook reminder fires. |
| `CHARACTER_SWITCH_COOLDOWN_SEC` | Optional cooldown in seconds between `/character` or voice-triggered persona switches. |
| `DEFAULT_SFX_VOLUME` / `DEFAULT_TTS_VOLUME` / `DEFAULT_BROWSER_STREAM_VOLUME` | Default playback volume multipliers (default `1.0`, clamped `0.0`–`1.5`). |
| `LLM_PROVIDER` / `LLM_BASE_URL` / `LLM_MODEL` | Initial LLM adapter defaults (`openai`, `https://api.openai.com/v1`, `gpt-4o`—all editable live via Model Profiles in the UI). |
| `MAX_CLIP_DURATION_SEC` / `DEFAULT_BITRATE` / `DEFAULT_FORMAT` | Videology extraction limits and defaults (`60.0`, `128k`, `mp3`). |

*(Additional bot env flags like `VC_ROLE_SYNC_ENABLED`, `VC_ROLE_CHANNEL_NAME` [`Chat`], `VC_ROLE_NAME` [`Chatting`], `VC_ROLE_GUILD_ID`, `VC_ROLE_CHANNEL_ID`, `VC_ROLE_ID`, and `REMINDER_CONFIRM_EPHEMERAL` are also supported and editable in the Bot Gateway UI.)*

#### Launch the Docker Stack

```bash
docker compose up -d --build
```

Once the containers are running, open the **Resonance Shell** in your browser:

* **Resonance Unified Shell (HTTPS):** `https://localhost:8440` *(plain `http://` on `:8440` redirects to `https://`)*
* **Discord Bot API / Docs (Direct):** `http://localhost:8443/docs`
* **Agent AI API / Docs (Direct):** `http://localhost:8444/docs`
* **Videology Media API / Docs (Direct):** `http://localhost:8445/docs`

> **HTTPS & LAN Access (`TLS_HOSTS`):** On first boot, the `web` container generates a persistent self-signed TLS certificate in `./data/certs` (or preserves custom `resonance.crt` / `resonance.key` files if you place them there). Setting `TLS_HOSTS=<your-lan-ip>` before starting lets you open `https://<your-lan-ip>:8440` over LAN and accept the certificate once to unlock browser Secure Context features like **Browser Audio Redirect** (`getDisplayMedia`).

To stop the Docker stack at any time:

```bash
docker compose down
```

---

## 3. First-Run Checklist & Discord Controls

### Getting Audio Flowing in Discord

1. **Check Routing & Sync Your Soundboard:**
   * When opened inside the Resonance Shell (`:8440`), the **Soundboard** automatically routes through the Shell's single-port `/proxy/bot` and `/proxy/videology` endpoints.
   * If you are running the Soundboard standalone (or targeting a custom Bot host / `API_KEY`), open **Soundboard → Settings & Routing**, set routing to **Discord Bot Relay**, and enter your Bot URL and API key.
   * Click **Sync Entire Library to Bot** so your clips are cached on the bot and exposed to the AI agent.
2. **Summon the Bot & Use Slash Commands:**
   * `/join` — Summon Resonance to your current voice channel (or move it there).
   * `/leave` — Disconnect from voice chat and stop active audio.
   * `/status` — Check VC connection, DAVE E2EE status, listening/mute state, and cached sound count.
   * `/mute` / `/listen` — Pause or resume voice transcription (reminders, join greetings, and soundboard SFX stay active while muted).
   * `/character [name]` — List available personas or switch active character & voice (with autocomplete).
   * `/gratification <target> <message>` — Silently queue a spoken greeting for someone's next VC join.
   * **Apps → Remind About This** — Right-click any Discord message to schedule a reminder for roles or members.
   * `/help` — View a private guide to all commands and voice features in Discord.
3. **Talk to Res & Stream Browser Audio:**
   * Say *"Hey Res"* (or *"Hey Resonance"*) in voice chat to open a conversation, ask it to play soundboard clips, set reminders, search the web, or switch characters.
   * Enable **Passive Auto-SFX DJ Mode** in **AGENT** settings so Res reacts to your VC conversation with sound effects automatically.
   * Click **STREAM** in the Shell header bar to capture a browser tab or system audio and pipe it live into Discord VC.

---

## 4. Testing & Building From Source

### Verify Source Changes in Docker (No Host Build Tools Needed)

Run the full `unittest` suite across `resonance`, `bot`, `agent`, and `videology` inside Docker:

```bash
docker compose --profile test run --rm --build test-runner
```

### Build Standalone Binaries Locally

Produce `resonance-server` and `Resonance` desktop packages for your current OS:

```bash
pip install -r requirements-desktop.txt pyinstaller
python packaging/build.py --target all --package
```

On Windows, run `python packaging/build.py --stage-only --fetch-native` after installing Python dependencies to stage `ffmpeg.exe`, `ffprobe.exe`, and `libopus-0.dll` before building. See [`packaging/README.md`](./packaging/README.md) for the CI/CD build matrix (`.github/workflows/build.yml`), `packaging/release_check.py` pre-flight checks, and release instructions.

---

## Proxmox / Debian 12 LXC Host Notes

When deploying inside an unprivileged Debian 12 LXC container for Docker:

1. Enable **Nesting** (and `keyctl` if needed) in the Proxmox container options so Docker runs cleanly.
2. Install Docker Engine (`curl -fsSL https://get.docker.com | sh`), clone the repository with submodules (`git clone --recurse-submodules ...`), copy `.env.example` to `.env`, set `TLS_HOSTS=<your-lxc-ip>` (e.g. `192.168.1.50`), and run `docker compose up -d --build`.
3. Open `https://<your-lxc-ip>:8440` and accept the self-signed certificate once in your browser to unlock HTTPS Secure Context features (such as **Browser Audio Redirect**).
4. Ensure host/router firewalls allow outbound ephemeral UDP traffic from the Bot container so Discord RTP / DAVE encrypted voice reception and transmission are not blocked.

Hope you enjoy!
