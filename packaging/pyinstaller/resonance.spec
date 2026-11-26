# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]
TARGET = os.getenv("RESONANCE_TARGET", "server").strip().lower()
if TARGET not in ("server", "desktop"):
    TARGET = "server"

BIN_STAGE_DIR = os.getenv("RESONANCE_BIN_STAGE_DIR", "").strip()

entry_script = (
    str(ROOT / "resonance" / "desktop.py")
    if TARGET == "desktop"
    else str(ROOT / "resonance" / "cli.py")
)
app_name = "Resonance" if TARGET == "desktop" else "resonance-server"
is_console = TARGET != "desktop"

datas = []
binaries = []

def _add_tree(src_rel: str, dst_rel: str, *, skip_names=()):
    src_path = ROOT / src_rel
    if not src_path.exists():
        return
    for item in src_path.rglob("*"):
        if not item.is_file():
            continue
        if any(part in ("__pycache__", ".git", ".pytest_cache", "tests") for part in item.parts):
            continue
        if item.name in skip_names or item.suffix == ".pyc":
            continue
        rel_parent = item.relative_to(src_path).parent
        target_dir = Path(dst_rel) / rel_parent
        datas.append((str(item), str(target_dir)))

# Static Web Shell + Submodule frontends
_add_tree("web", "web", skip_names=("nginx.conf", "README.md"))
_add_tree("modules/soundboard", "modules/soundboard", skip_names=(".gitignore", ".gitattributes", "README.md"))
_add_tree("modules/bot/web", "modules/bot/web")
_add_tree("modules/agent/web", "modules/agent/web")
_add_tree("modules/videology/web", "modules/videology/web")

# Worker Python modules kept accessible cleanly via get_resource_root()
_add_tree("modules/bot/bot_app", "modules/bot/bot_app")
if (ROOT / "modules/bot/bot.py").is_file():
    datas.append((str(ROOT / "modules/bot/bot.py"), "modules/bot"))
_add_tree("modules/agent/app", "modules/agent/app")
_add_tree("modules/videology/videology_app", "modules/videology/videology_app")

# Bundled application icon assets (used by tray, window, and OS bundle metadata)
icon_png = ROOT / "packaging" / "icons" / "resonance.png"
icon_ico = ROOT / "packaging" / "icons" / "resonance.ico"
icon_icns = ROOT / "packaging" / "icons" / "resonance.icns"
if icon_png.is_file():
    datas.append((str(icon_png), "packaging/icons"))

if sys.platform == "darwin" and icon_icns.is_file():
    exe_icon = str(icon_icns)
elif sys.platform == "win32" and icon_ico.is_file():
    exe_icon = str(icon_ico)
elif icon_png.is_file():
    exe_icon = str(icon_png)
else:
    exe_icon = None

# Stage bundled FFmpeg / FFprobe / libopus binaries if provided
if BIN_STAGE_DIR and Path(BIN_STAGE_DIR).is_dir():
    for bin_file in Path(BIN_STAGE_DIR).iterdir():
        if bin_file.is_file():
            binaries.append((str(bin_file), "bin"))

# Third-party data files (faster-whisper VAD assets, certifi CA bundle, yt-dlp, etc.)
for pkg in ("faster_whisper", "certifi", "yt_dlp", "webview", "pystray"):
    try:
        datas.extend(collect_data_files(pkg))
    except Exception:
        pass

hiddenimports = [
    "resonance",
    "resonance.cli",
    "resonance.desktop",
    "resonance.gateway",
    "resonance.logging_setup",
    "resonance.paths",
    "resonance.runtimes",
    "resonance.supervisor",
    "resonance.workers",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "websockets.legacy",
    "websockets.legacy.client",
    "websockets.legacy.server",
    "discord",
    "discord.ext.voice_recv",
    "davey",
    "edge_tts",
    "faster_whisper",
    "ddgs",
    "yt_dlp",
    "sqlite3",
]

for pkg in ("uvicorn", "fastapi", "starlette", "pydantic", "httpx", "websockets"):
    try:
        hiddenimports.extend(collect_submodules(pkg))
    except Exception:
        pass

if TARGET == "desktop":
    desktop_pkgs = ["webview", "pystray", "PIL"]
    if sys.platform == "darwin":
        desktop_pkgs.extend(["objc", "Foundation", "AppKit", "WebKit", "Cocoa", "PyObjCTools"])
        hiddenimports.extend(["Quartz", "Security", "UniformTypeIdentifiers"])
    for pkg in desktop_pkgs:
        try:
            hiddenimports.extend(collect_submodules(pkg))
        except Exception:
            pass

a = Analysis(
    [entry_script],
    pathex=[
        str(ROOT),
        str(ROOT / "modules" / "bot"),
        str(ROOT / "modules" / "agent"),
        str(ROOT / "modules" / "videology"),
    ],
    binaries=binaries,
    datas=datas,
    hiddenimports=list(dict.fromkeys(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "IPython"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=app_name,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=is_console,
    icon=exe_icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=app_name,
)

if TARGET == "desktop" and sys.platform == "darwin":
    import plistlib

    info_plist_path = os.getenv("RESONANCE_INFO_PLIST", "").strip() or str(
        ROOT / "packaging" / "macos" / "Info.plist"
    )
    with open(info_plist_path, "rb") as _plist_f:
        info_plist_data = plistlib.load(_plist_f)
    app = BUNDLE(
        coll,
        name="Resonance.app",
        icon=exe_icon,
        bundle_identifier="io.resonance.desktop",
        info_plist=info_plist_data,
    )
