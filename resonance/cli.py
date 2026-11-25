import argparse
import os
import signal
import sys
import threading
import webbrowser
from pathlib import Path
from typing import List, Optional

import uvicorn

if __package__ in (None, ""):
    _repo_root = str(Path(__file__).resolve().parent.parent)
    if _repo_root not in sys.path:
        sys.path.insert(0, _repo_root)

from resonance import __version__
from resonance.gateway import create_gateway_app
from resonance.paths import ServiceDirs, resolve_data_root
from resonance.runtimes import get_runtime_status, prepare_bundled_env
from resonance.supervisor import ResonanceSupervisor
from resonance.workers import run_worker


def _print_banner(
    *,
    host: str,
    port: int,
    dirs: ServiceDirs,
    enable_bot: bool,
    enable_agent: bool,
    enable_videology: bool,
    bot_port: int,
    agent_port: int,
    videology_port: int,
) -> None:
    rt = get_runtime_status(data_root=dirs.root)
    display_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    js_rt = rt["jsRuntime"]["name"] if rt.get("jsRuntime") else "on-demand (first YT extract)"
    ffmpeg_ok = "bundled/ready" if rt.get("ffmpeg") else "missing (install ffmpeg or use bundled build)"
    opus_ok = "ready" if rt.get("opus") else "auto-detect"

    lines = [
        "================================================================",
        f"  RESONANCE HEADLESS SERVER v{__version__}",
        "================================================================",
        f"  Web Shell     : http://{display_host}:{port}",
        f"  Data Root     : {dirs.root}",
        f"  Services      : Bot(:{bot_port})={'ON' if enable_bot else 'OFF'} | "
        f"Agent(:{agent_port})={'ON' if enable_agent else 'OFF'} | "
        f"Videology(:{videology_port})={'ON' if enable_videology else 'OFF'}",
        f"  Runtimes      : ffmpeg={ffmpeg_ok} | opus={opus_ok} | js={js_rt}",
        "  Press Ctrl+C to gracefully disconnect Discord VC & stop.",
        "================================================================",
    ]
    sys.stdout.write("\n".join(lines) + "\n")
    sys.stdout.flush()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resonance-server",
        description="Resonance unified headless server CLI (Web Shell + Bot + Agent + Videology)",
    )
    parser.add_argument("--host", default=os.getenv("WEB_HOST", "0.0.0.0"), help="Web shell bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.getenv("WEB_PORT", "8440")), help="Web shell port (default: 8440)")
    parser.add_argument("--bot-port", type=int, default=int(os.getenv("BOT_PORT", "8443")), help="Internal Bot API port")
    parser.add_argument("--agent-port", type=int, default=int(os.getenv("AGENT_PORT", "8444")), help="Internal Agent API port")
    parser.add_argument("--videology-port", type=int, default=int(os.getenv("VIDEOLOGY_PORT", "8445")), help="Internal Videology API port")
    parser.add_argument("--data-dir", default=None, help="Persistent data root (default: ./data)")
    parser.add_argument("--env-file", default=None, help="Path to .env file")
    parser.add_argument("--no-bot", action="store_true", help="Disable Discord Bot worker")
    parser.add_argument("--no-agent", action="store_true", help="Disable Agent AI Brain worker")
    parser.add_argument("--no-videology", action="store_true", help="Disable Videology extraction worker")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI color log tags")
    parser.add_argument("--open-browser", action="store_true", help="Open Web Shell in default browser on startup")
    parser.add_argument("--worker", choices=["bot", "agent", "videology"], default=None, help=argparse.SUPPRESS)
    parser.add_argument("--app-mode", choices=["cli", "desktop"], default="cli", help=argparse.SUPPRESS)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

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

    if args.env_file:
        try:
            from dotenv import load_dotenv

            env_path = Path(args.env_file).expanduser()
            if env_path.is_file():
                load_dotenv(dotenv_path=str(env_path), override=False)
        except ImportError:
            pass

    data_root = resolve_data_root(args.data_dir, app_mode="cli")
    dirs = ServiceDirs.from_root(data_root)
    dirs.ensure_all()
    prepare_bundled_env(data_root=dirs.root)

    enable_bot = not args.no_bot
    enable_agent = not args.no_agent
    enable_videology = not args.no_videology

    supervisor = ResonanceSupervisor(
        dirs=dirs,
        worker_host="127.0.0.1",
        bot_port=args.bot_port,
        agent_port=args.agent_port,
        videology_port=args.videology_port,
        enable_bot=enable_bot,
        enable_agent=enable_agent,
        enable_videology=enable_videology,
        env_file=args.env_file,
        app_mode="cli",
        use_color=False if args.no_color else None,
    )

    _print_banner(
        host=args.host,
        port=args.port,
        dirs=dirs,
        enable_bot=enable_bot,
        enable_agent=enable_agent,
        enable_videology=enable_videology,
        bot_port=args.bot_port,
        agent_port=args.agent_port,
        videology_port=args.videology_port,
    )

    gateway_app = create_gateway_app(
        dirs=dirs,
        supervisor=supervisor,
        worker_host="127.0.0.1",
        bot_port=args.bot_port,
        agent_port=args.agent_port,
        videology_port=args.videology_port,
        app_mode="cli",
    )

    if args.open_browser:
        target_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
        threading.Timer(1.5, lambda: webbrowser.open(f"http://{target_host}:{args.port}")).start()

    config = uvicorn.Config(
        gateway_app,
        host=args.host,
        port=args.port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)

    def _handle_sig(*_args):
        server.should_exit = True

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _handle_sig)
            except Exception:
                pass

    try:
        server.run()
    finally:
        supervisor.stop_all()
        supervisor.log("SHELL", "Resonance server stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
