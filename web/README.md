# Resonance Unified Web Shell

The Web Shell (`resonance_web`, port `8440` over HTTPS) is served by Nginx and hosts all four Resonance modules inside a hardware-deck interface.

## Responsibilities

- **Single-Port HTTPS & Auto-Generated SAN Cert**: Listens on TLS (`:8440` -> `:443`), redirects accidental plain-HTTP requests on `:8440` (`error_page 497`) to `https://`, and auto-generates a persistent self-signed certificate in `./data/certs` (embedding `TLS_HOSTS` LAN IPs/hostnames as Subject Alternative Names).
- **Submodule Stage**: Embeds `Soundboard`, `Videology`, `Agent`, and `Bot` inside a unified stage iframe (`/#soundboard`, `/#videology`, `/#agent`, `/#bot`).
- **Single-Origin Proxy & Orchestrator**: Exposes `/api/shell/status` and `/proxy/{bot,agent,videology}/*` (HTTP, SSE, and `wss://` WebSockets) so all API and Browser Audio Redirect traffic stays inside the same HTTPS origin without Mixed Content warnings.
- **Bridge Sync Protocol**: Broadcasts `RESONANCE_SYNC` (theme CSS tokens, service endpoints, and Agent state snapshot) and incremental `RESONANCE_AGENT_STATE` updates over `postMessage`, and handles `RESONANCE_MODULE_READY`, `RESONANCE_STOP_ALL`, `RESONANCE_TRIGGER_WAKE`, and `RESONANCE_TOGGLE_MUTE` messages from embedded modules.
- **Settings Drawer & Themes**: Stores custom service endpoints (`resonance_endpoints`) and active theme tokens in browser `localStorage`.
