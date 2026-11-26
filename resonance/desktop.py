import argparse
import os
import platform
import socket
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional

if __package__ in (None, ""):
    _repo_root = str(Path(__file__).resolve().parent.parent)
    if _repo_root not in sys.path:
        sys.path.insert(0, _repo_root)

from resonance import __version__
from resonance.logging_setup import append_log_line, setup_desktop_logging
from resonance.paths import ServiceDirs, get_resource_root, is_frozen, resolve_data_root
from resonance.runtimes import get_runtime_status, prepare_bundled_env


def _pick_port(preferred: int) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])


def _wait_for_gateway(port: int, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    url = f"http://127.0.0.1:{port}/api/shell/status"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


def _resolve_app_icon_path() -> Optional[Path]:
    res_root = get_resource_root()
    for rel in (
        Path("packaging") / "icons" / "resonance.png",
        Path("web") / "favicon.png",
    ):
        cand = res_root / rel
        if cand.is_file():
            return cand
    return None


def _create_tray_image():
    from PIL import Image, ImageDraw

    icon_path = _resolve_app_icon_path()
    if icon_path is not None:
        try:
            with Image.open(icon_path) as loaded:
                return loaded.convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
        except Exception:
            pass

    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, size - 4, size - 4), fill=(17, 19, 22, 255), outline=(16, 185, 129, 255), width=4)
    draw.ellipse((20, 20, size - 20, size - 20), fill=(16, 185, 129, 255))
    return img


def _should_use_pystray(no_tray: bool, platform_name: Optional[str] = None) -> bool:
    """
    On macOS (darwin), pystray uses AppKit NSStatusBar/NSApplication which conflicts
    with pywebview's Cocoa main-thread event loop when started on a worker thread.
    macOS uses the native .app Dock icon and application menu bar instead.
    """
    if no_tray:
        return False
    plat = platform_name or sys.platform
    return plat != "darwin"


def _build_macos_webview_menu(open_browser_cb, stop_audio_cb):
    if sys.platform != "darwin":
        return None
    try:
        from webview.menu import Menu, MenuAction

        return [
            Menu(
                "Resonance",
                [
                    MenuAction("Open in Browser", open_browser_cb),
                    MenuAction("Stop All Audio", stop_audio_cb),
                ],
            )
        ]
    except Exception:
        return None


def build_desktop_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="Resonance", description="Resonance Standalone Desktop App")
    parser.add_argument("--port", type=int, default=int(os.getenv("WEB_PORT", "8440")), help="Local gateway port")
    parser.add_argument("--bot-port", type=int, default=int(os.getenv("BOT_PORT", "8443")), help="Local Bot API port")
    parser.add_argument("--agent-port", type=int, default=int(os.getenv("AGENT_PORT", "8444")), help="Local Agent API port")
    parser.add_argument("--videology-port", type=int, default=int(os.getenv("VIDEOLOGY_PORT", "8445")), help="Local Videology API port")
    parser.add_argument("--data-dir", default=None, help="Override persistent data root")
    parser.add_argument("--env-file", default=None, help="Optional .env file")
    parser.add_argument("--remote", default=None, help="Start connected to a remote Resonance server URL")
    parser.add_argument("--no-tray", action="store_true", help="Disable system tray icon")
    parser.add_argument("--worker", choices=["bot", "agent", "videology"], default=None, help=argparse.SUPPRESS)
    parser.add_argument("--app-mode", choices=["cli", "desktop"], default="desktop", help=argparse.SUPPRESS)
    parser.add_argument("--host", default="127.0.0.1", help=argparse.SUPPRESS)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_desktop_parser()
    args = parser.parse_args(argv)

    # Support multicall worker dispatch inside the frozen desktop executable
    if args.worker:
        from resonance.workers import run_worker

        return run_worker(
            args.worker,
            host="127.0.0.1",
            port=args.port if args.port != 8440 else None,
            bot_port=args.bot_port,
            agent_port=args.agent_port,
            videology_port=args.videology_port,
            data_dir=args.data_dir,
            env_file=args.env_file,
            app_mode=args.app_mode,
        )

    data_root = resolve_data_root(args.data_dir, app_mode="desktop")
    dirs = ServiceDirs.from_root(data_root)
    dirs.ensure_all()
    log_path = setup_desktop_logging(dirs.logs)
    prepare_bundled_env(data_root=dirs.root)

    try:
        return _run_desktop_app(args, dirs, log_path)
    except Exception:
        tb = traceback.format_exc()
        append_log_line(log_path, f"FATAL DESKTOP STARTUP ERROR:\n{tb}")
        try:
            sys.stderr.write(f"FATAL DESKTOP STARTUP ERROR:\n{tb}\n")
            sys.stderr.flush()
        except Exception:
            pass
        return 1


def _run_desktop_app(args: argparse.Namespace, dirs: ServiceDirs, log_path: Path) -> int:
    import uvicorn

    from resonance.gateway import _load_desktop_prefs, create_gateway_app
    from resonance.supervisor import ResonanceSupervisor

    if args.remote:
        prefs = _load_desktop_prefs(dirs)
        prefs["mode"] = "remote"
        prefs["remoteUrl"] = args.remote.strip().rstrip("/")
        try:
            dirs.desktop_config.write_text(__import__("json").dumps(prefs, indent=2), encoding="utf-8")
        except Exception:
            pass

    web_port = _pick_port(args.port)
    bot_port = _pick_port(args.bot_port)
    agent_port = _pick_port(args.agent_port)
    videology_port = _pick_port(args.videology_port)

    supervisor = ResonanceSupervisor(
        dirs=dirs,
        worker_host="127.0.0.1",
        bot_port=bot_port,
        agent_port=agent_port,
        videology_port=videology_port,
        env_file=args.env_file,
        app_mode="desktop",
        use_color=False,
    )

    rt_status = get_runtime_status(data_root=dirs.root)
    supervisor.log(
        "SHELL",
        f"Starting Resonance Desktop v{__version__} ({sys.platform}/{platform.machine()}) "
        f"frozen={is_frozen()} data={dirs.root} log={log_path}",
    )
    supervisor.log(
        "SHELL",
        f"Ports: shell={web_port} bot={bot_port} agent={agent_port} videology={videology_port} | "
        f"ffmpeg={rt_status.get('ffmpeg') or 'missing'} opus={rt_status.get('opus') or 'missing'}",
    )

    state: Dict[str, Any] = {
        "window": None,
        "tray": None,
        "quitting": False,
        "server": None,
        "gateway_error": None,
        "mode": _load_desktop_prefs(dirs).get("mode", "local"),
    }

    def _on_mode_changed(new_prefs: Dict[str, Any]) -> None:
        state["mode"] = new_prefs.get("mode", "local")

    gateway_app = create_gateway_app(
        dirs=dirs,
        supervisor=supervisor,
        worker_host="127.0.0.1",
        bot_port=bot_port,
        agent_port=agent_port,
        videology_port=videology_port,
        app_mode="desktop",
        on_mode_changed=_on_mode_changed,
    )

    uv_config = uvicorn.Config(
        gateway_app,
        host="127.0.0.1",
        port=web_port,
        log_level="info",
        access_log=False,
    )
    server = uvicorn.Server(uv_config)
    state["server"] = server

    def _run_gateway() -> None:
        try:
            server.run()
        except Exception as exc:
            state["gateway_error"] = exc
            supervisor.log("SHELL", f"Gateway crashed:\n{traceback.format_exc()}", is_err=True)

    gw_thread = threading.Thread(target=_run_gateway, name="resonance-gateway", daemon=True)
    gw_thread.start()

    gateway_ready = _wait_for_gateway(web_port, timeout=15.0)
    shell_url = f"http://127.0.0.1:{web_port}"
    if gateway_ready:
        supervisor.log("SHELL", f"Gateway ready at {shell_url}")
    else:
        supervisor.log(
            "SHELL",
            f"Gateway did not answer within timeout at {shell_url} (error={state['gateway_error']})",
            is_err=True,
        )

    def _shutdown_all() -> None:
        if state["quitting"]:
            return
        state["quitting"] = True
        supervisor.log("SHELL", "Shutting down Resonance Desktop...")
        try:
            if state["tray"] is not None:
                state["tray"].stop()
        except Exception:
            pass
        try:
            server.should_exit = True
        except Exception:
            pass
        supervisor.stop_all()
        try:
            if state["window"] is not None:
                state["window"].destroy()
        except Exception:
            pass

    def _open_browser(*_a) -> None:
        webbrowser.open(shell_url)

    def _stop_all_audio(*_a) -> None:
        import urllib.request as _ur

        for path in (f"{shell_url}/proxy/bot/api/stop", f"{shell_url}/proxy/agent/api/interrupt"):
            try:
                req = _ur.Request(path, method="POST", data=b"")
                _ur.urlopen(req, timeout=2.0).close()
            except Exception:
                pass

    def _run_browser_fallback(reason: str) -> int:
        supervisor.log("SHELL", f"{reason}; opening {shell_url} in default browser...", is_err=True)
        if gateway_ready:
            _open_browser()
        try:
            gw_thread.join()
        except KeyboardInterrupt:
            pass
        finally:
            _shutdown_all()
        return 0 if gateway_ready else 1

    try:
        import webview
    except Exception as exc:
        supervisor.log("SHELL", f"pywebview import failed: {exc}\n{traceback.format_exc()}", is_err=True)
        return _run_browser_fallback("pywebview unavailable")

    try:
        window = webview.create_window(
            title=f"Resonance v{__version__}",
            url=shell_url,
            width=1380,
            height=880,
            min_size=(1024, 680),
            background_color="#070809",
        )
        state["window"] = window
    except Exception as exc:
        supervisor.log("SHELL", f"Failed to create pywebview window: {exc}\n{traceback.format_exc()}", is_err=True)
        return _run_browser_fallback("pywebview window creation failed")

    tray_available = False
    if _should_use_pystray(args.no_tray):
        try:
            import pystray

            def _show_window(*_a):
                try:
                    window.show()
                    window.restore()
                except Exception:
                    pass

            icon = pystray.Icon(
                "resonance",
                _create_tray_image(),
                "Resonance",
                menu=pystray.Menu(
                    pystray.MenuItem("Open Resonance", _show_window, default=True),
                    pystray.MenuItem("Open in Browser", _open_browser),
                    pystray.Menu.SEPARATOR,
                    pystray.MenuItem("Stop All Audio", _stop_all_audio),
                    pystray.Menu.SEPARATOR,
                    pystray.MenuItem("Quit Resonance", lambda *_a: _shutdown_all()),
                ),
            )
            state["tray"] = icon
            tray_available = True
        except Exception as exc:
            supervisor.log("SHELL", f"System tray disabled ({exc})", is_err=False)
            tray_available = False
    elif sys.platform == "darwin" and not args.no_tray:
        supervisor.log("SHELL", "macOS mode: using native Dock and menu bar controls")

    def _on_closing():
        if state["quitting"]:
            return True
        prefs = _load_desktop_prefs(dirs)
        if tray_available and prefs.get("minimizeToTray", True):
            try:
                window.hide()
                return False
            except Exception:
                pass
        _shutdown_all()
        return True

    window.events.closing += _on_closing

    def _start_tray():
        if tray_available and state["tray"] is not None:
            try:
                state["tray"].run()
            except Exception as exc:
                supervisor.log("SHELL", f"System tray loop exited: {exc}", is_err=True)

    if tray_available:
        threading.Thread(target=_start_tray, name="resonance-tray", daemon=True).start()

    native_menu = _build_macos_webview_menu(_open_browser, _stop_all_audio)
    app_icon = _resolve_app_icon_path()
    start_kwargs: Dict[str, Any] = {"debug": False}
    if native_menu:
        start_kwargs["menu"] = native_menu
    if app_icon is not None:
        start_kwargs["icon"] = str(app_icon)

    try:
        try:
            webview.start(**start_kwargs)
        except TypeError:
            start_kwargs.pop("icon", None)
            try:
                webview.start(**start_kwargs)
            except TypeError:
                webview.start(debug=False)
    except Exception as exc:
        supervisor.log("SHELL", f"pywebview event loop failed: {exc}\n{traceback.format_exc()}", is_err=True)
        return _run_browser_fallback("pywebview failed to start")
    finally:
        _shutdown_all()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
