import os
import sys
from pathlib import Path
from typing import Optional

from .paths import ServiceDirs, get_resource_root, resolve_data_root
from .runtimes import prepare_bundled_env


def _load_env_file(env_file: Optional[str]) -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    if env_file:
        p = Path(env_file).expanduser()
        if p.is_file():
            load_dotenv(dotenv_path=str(p), override=False)
            return
    cwd_env = Path.cwd() / ".env"
    if cwd_env.is_file():
        load_dotenv(dotenv_path=str(cwd_env), override=False)


def _prepend_sys_path(path: Path) -> None:
    s = str(path.resolve())
    if s in sys.path:
        sys.path.remove(s)
    sys.path.insert(0, s)


def run_worker(
    service: str,
    *,
    host: str = "127.0.0.1",
    port: Optional[int] = None,
    bot_port: int = 8443,
    agent_port: int = 8444,
    videology_port: int = 8445,
    data_dir: Optional[str] = None,
    env_file: Optional[str] = None,
    app_mode: str = "cli",
) -> int:
    """
    Multicall worker entrypoint for launching bot, agent, or videology in an isolated
    process without top-level module namespace collisions.
    """
    _load_env_file(env_file)
    res_root = get_resource_root()
    root_dir = resolve_data_root(data_dir, app_mode=app_mode)
    dirs = ServiceDirs.from_root(root_dir)
    dirs.ensure_all()
    prepare_bundled_env(data_root=dirs.root)

    # Flush logs immediately so the supervisor captures every line in real time
    os.environ["PYTHONUNBUFFERED"] = "1"
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(line_buffering=True)
            sys.stderr.reconfigure(line_buffering=True)
        except Exception:
            pass

    import uvicorn

    if service == "bot":
        target_port = int(port or os.getenv("BOT_PORT", str(bot_port)))
        os.environ["DATA_DIR"] = str(dirs.bot)
        os.environ["BOT_PORT"] = str(target_port)
        mod_dir = res_root / "modules" / "bot"
        _prepend_sys_path(mod_dir)
        from bot import app as bot_app  # type: ignore

        uvicorn.run(bot_app, host=host, port=target_port, log_level="info")
        return 0

    if service == "agent":
        target_port = int(port or os.getenv("AGENT_PORT", str(agent_port)))
        os.environ["DATA_DIR"] = str(dirs.agent)
        os.environ["AGENT_PORT"] = str(target_port)
        os.environ["HF_HOME"] = str(dirs.hf_cache)
        os.environ.setdefault("BOT_BASE_URL", f"http://127.0.0.1:{bot_port}")
        mod_dir = res_root / "modules" / "agent"
        _prepend_sys_path(mod_dir)
        from app.main import app as agent_app  # type: ignore

        uvicorn.run(agent_app, host=host, port=target_port, log_level="info")
        return 0

    if service == "videology":
        target_port = int(port or os.getenv("VIDEOLOGY_PORT", str(videology_port)))
        os.environ["DATA_DIR"] = str(dirs.videology)
        os.environ["VIDEOLOGY_PORT"] = str(target_port)
        os.environ["RESONANCE_DATA_ROOT"] = str(dirs.root)
        mod_dir = res_root / "modules" / "videology"
        _prepend_sys_path(mod_dir)
        from videology_app.server import create_app as create_videology_app  # type: ignore

        videology_app = create_videology_app()
        uvicorn.run(videology_app, host=host, port=target_port, log_level="info")
        return 0

    raise ValueError(f"Unknown worker service: {service}")
