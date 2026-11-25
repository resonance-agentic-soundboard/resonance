import argparse
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from typing import Any, Dict, List, Optional

import uvicorn

from . import __version__
from .gateway import _load_desktop_prefs, create_gateway_app
from .paths import ServiceDirs, resolve_data_root
from .runtimes import prepare_bundled_env
from .supervisor import ResonanceSupervisor
from .workers import run_worker


def _pick_port(preferred: int) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])


def _wait_for_gateway(port: int, timeout: float = 10.0) -> bool:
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


def _create_tray_image():
    from PIL import Image, ImageDraw

    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, size - 4, size - 4), fill=(17, 19, 22, 255), outline=(16, 185, 129, 255), width=4)
    draw.ellipse((20, 20, size - 20, size - 20), fill=(16, 185, 129, 255))
    return img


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
    prepare_bundled_env(data_root=dirs.root)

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

    state: Dict[str, Any] = {
        "window": None,
        "tray": None,
        "quitting": False,
        "server": None,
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
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(uv_config)
    state["server"] = server

    gw_thread = threading.Thread(target=server.run, name="resonance-gateway", daemon=True)
    gw_thread.start()
    _wait_for_gateway(web_port, timeout=10.0)

    shell_url = f"http://127.0.0.1:{web_port}"

    def _shutdown_all() -> None:
        if state["quitting"]:
            return
        state["quitting"] = True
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

    try:
        import webview
    except ImportError:
        supervisor.log("SHELL", f"pywebview not installed; opening {shell_url} in browser...")
        webbrowser.open(shell_url)
        try:
            gw_thread.join()
        except KeyboardInterrupt:
            pass
        finally:
            _shutdown_all()
        return 0

    window = webview.create_window(
        title=f"Resonance v{__version__}",
        url=shell_url,
        width=1380,
        height=880,
        min_size=(1024, 680),
        background_color="#070809",
    )
    state["window"] = window

    tray_available = False
    if not args.no_tray:
        try:
            import pystray

            def _show_window(*_a):
                try:
                    window.show()
                    window.restore()
                except Exception:
                    pass

            def _open_browser(*_a):
                webbrowser.open(shell_url)

            def _stop_all_audio(*_a):
                import urllib.request as _ur

                for path in (f"{shell_url}/proxy/bot/api/stop", f"{shell_url}/proxy/agent/api/interrupt"):
                    try:
                        req = _ur.Request(path, method="POST", data=b"")
                        _ur.urlopen(req, timeout=2.0).close()
                    except Exception:
                        pass

            def _quit_app(*_a):
                _shutdown_all()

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
                    pystray.MenuItem("Quit Resonance", _quit_app),
                ),
            )
            state["tray"] = icon
            tray_available = True
        except Exception:
            tray_available = False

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
            except Exception:
                pass

    if tray_available:
        threading.Thread(target=_start_tray, name="resonance-tray", daemon=True).start()

    try:
        webview.start(debug=False)
    finally:
        _shutdown_all()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
