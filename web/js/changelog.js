/**
 * Resonance Release Changelog Manifest
 * Append new versions at the top of RESONANCE_CHANGELOG to surface them
 * in the About -> Changelog tab.
 */
window.RESONANCE_APP_VERSION = "1.3.1";

window.RESONANCE_CHANGELOG = [
  {
    version: "1.3.1",
    title: "macOS Desktop Launch, Logging & Bundle Signing",
    tag: "Latest",
    summary: "Fixes silent launch failures on Apple Silicon macOS desktop builds and adds persistent diagnostic logging.",
    changes: [
      {
        type: "fixed",
        text: "Resolved Cocoa/AppKit main-thread conflict on macOS by using native Dock and menu bar controls instead of a background tray thread, with automatic browser fallback if WebKit fails to initialize.",
      },
      {
        type: "added",
        text: "Persistent rotating desktop startup, worker, and crash log files saved to the platform data directory (logs/resonance.log).",
      },
      {
        type: "fixed",
        text: "Relocated bundled macOS FFmpeg/libopus dylib dependencies to @loader_path and added deep ad-hoc codesigning plus local networking ATS rules for Apple Silicon bundles.",
      },
    ],
  },
  {
    version: "1.3.0",
    title: "Unified Packaging, Desktop & Shell Polish",
    tag: "Release",
    summary: "Standalone Desktop & CLI distributions, single-port gateway routing, and browser audio streaming.",
    changes: [
      {
        type: "added",
        text: "Standalone Desktop App (Resonance) and Headless CLI (resonance-server) packages for Windows, macOS, and Linux with bundled FFmpeg and libopus.",
      },
      {
        type: "added",
        text: "Local Stack / Remote Server execution mode switcher in the Shell Drawer for pointing Desktop clients at headless :8440 servers.",
      },
      {
        type: "added",
        text: "Browser Audio Redirect (STREAM) quick-toggle in the Shell header to pipe browser tab or system audio live into Discord VC.",
      },
      {
        type: "added",
        text: "On-demand Deno JS runtime fetcher for YouTube extraction and subtle Shell accreditation, About plaque, and Changelog viewer.",
      },
      {
        type: "improved",
        text: "Single-port :8440 ASGI proxy (/proxy/{bot,agent,videology}) and zero-.env first-launch configuration via UI.",
      },
    ],
  },
  {
    version: "1.2.0",
    title: "Agentic Voice, Personas & Videology",
    tag: "Milestone",
    summary: "Voice-interactive AI companion, character/model profiles, reminders, and in-app media clipping.",
    changes: [
      {
        type: "added",
        text: "Resonance Agent (:8444) with Silero VAD, local faster-whisper / OpenAI STT, multi-provider LLM adapters, and Passive Auto-SFX DJ mode.",
      },
      {
        type: "added",
        text: "Character & Model Profiles with instant switching via /character, voice command, or UI, plus soundboard category anchoring.",
      },
      {
        type: "added",
        text: "Voice-activated reminders, Discord message context reminders, /gratification join greetings, and multi-user transcription webhooks.",
      },
      {
        type: "added",
        text: "Videology Engine (:8445) for in-app YouTube audio extraction, start/end range trimming, and canonical ID caching.",
      },
    ],
  },
  {
    version: "1.1.0",
    title: "Discord Bot Relay & Hardware Shell",
    tag: "Milestone",
    summary: "Discord voice gateway integration and unified multi-module control plane.",
    changes: [
      {
        type: "added",
        text: "Discord Bot Gateway (:8443) featuring DAVE E2EE voice receive, 48kHz PCM CUT / STACK mixer, slash commands, and VC role sync.",
      },
      {
        type: "added",
        text: "Unified Resonance Hardware Control Shell (:8440) with stack health telemetry popover, master gain dial, and cross-module theme broadcasting.",
      },
      {
        type: "improved",
        text: "Direct Soundboard-to-Bot library syncing so local soundboard clips can be triggered over Discord VC and exposed to the Agent.",
      },
    ],
  },
  {
    version: "1.0.0",
    title: "Core Soundboard Deck",
    tag: "Origin",
    summary: "Portable zero-backend tactile soundboard built for instant browser playback.",
    changes: [
      {
        type: "added",
        text: "Zero-backend Web Audio + IndexedDB soundboard with hardware MPC pad grid, profiles, hotkey triggers, and ZIP import/export.",
      },
    ],
  },
];
