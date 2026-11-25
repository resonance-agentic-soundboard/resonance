import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_executable_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_resource_root() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    return Path(__file__).resolve().parent.parent


def has_portable_marker() -> bool:
    if os.getenv("RESONANCE_PORTABLE", "").strip().lower() in ("1", "true", "yes"):
        return True
    exe_dir = get_executable_dir()
    return (exe_dir / ".portable").exists() or (exe_dir / "portable.txt").exists()


def resolve_data_root(explicit_dir: Optional[str] = None, *, app_mode: str = "cli") -> Path:
    """
    Resolve the root directory for Resonance persistent data.
    Precedence:
      1. Explicit CLI flag (--data-dir)
      2. RESONANCE_DATA_DIR or DATA_DIR environment variable
      3. Portable ./data next to executable/CWD (default for CLI & source & .portable desktop)
      4. OS standard user data directory for installed desktop builds
    """
    if explicit_dir and str(explicit_dir).strip():
        return Path(str(explicit_dir).strip()).expanduser().resolve()

    env_dir = (os.getenv("RESONANCE_DATA_DIR") or os.getenv("DATA_DIR") or "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()

    if app_mode == "desktop" and is_frozen() and not has_portable_marker():
        if sys.platform == "win32":
            base = Path(os.getenv("APPDATA") or (Path.home() / "AppData" / "Roaming"))
            return (base / "Resonance").resolve()
        if sys.platform == "darwin":
            return (Path.home() / "Library" / "Application Support" / "Resonance").resolve()
        xdg = os.getenv("XDG_DATA_HOME", "").strip()
        base = Path(xdg).expanduser() if xdg else (Path.home() / ".local" / "share")
        return (base / "resonance").resolve()

    if is_frozen() and has_portable_marker():
        return (get_executable_dir() / "data").resolve()

    return (Path.cwd() / "data").resolve()


@dataclass(frozen=True)
class ServiceDirs:
    root: Path
    bot: Path
    agent: Path
    videology: Path
    runtimes: Path
    runtimes_bin: Path
    hf_cache: Path
    logs: Path
    desktop_config: Path

    @classmethod
    def from_root(cls, root: Path) -> "ServiceDirs":
        resolved = root.resolve()
        runtimes = resolved / "runtimes"
        return cls(
            root=resolved,
            bot=resolved / "bot",
            agent=resolved / "agent",
            videology=resolved / "videology",
            runtimes=runtimes,
            runtimes_bin=runtimes / "bin",
            hf_cache=runtimes / "hf_cache",
            logs=resolved / "logs",
            desktop_config=resolved / "desktop_config.json",
        )

    def ensure_all(self) -> None:
        for d in (
            self.root,
            self.bot,
            self.agent,
            self.videology,
            self.runtimes,
            self.runtimes_bin,
            self.hf_cache,
            self.logs,
        ):
            d.mkdir(parents=True, exist_ok=True)
