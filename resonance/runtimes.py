import ctypes.util
import os
import platform
import shutil
import stat
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .paths import get_executable_dir, get_resource_root

_DENO_LOCK = threading.Lock()

_OPUS_CANDIDATE_NAMES: Tuple[str, ...] = (
    "libopus-0.dll",
    "opus.dll",
    "libopus.dll",
    "libopus.0.dylib",
    "libopus.dylib",
    "libopus.so.0",
    "libopus.so",
)


def get_bundled_bin_dirs() -> List[Path]:
    res_root = get_resource_root()
    exe_dir = get_executable_dir()
    candidates = [
        res_root / "bin",
        exe_dir / "bin",
        exe_dir / "_internal" / "bin",
        res_root / "bin" / sys_platform_tag(),
    ]
    seen: set[str] = set()
    out: List[Path] = []
    for cand in candidates:
        try:
            key = str(cand.resolve())
        except Exception:
            key = str(cand)
        if key not in seen and cand.is_dir():
            seen.add(key)
            out.append(cand)
    return out


def sys_platform_tag() -> str:
    import sys

    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def _prepend_path_dirs(dirs: List[Path]) -> str:
    current = os.environ.get("PATH", "")
    parts = [p for p in current.split(os.pathsep) if p]
    existing_norm = {os.path.normcase(p) for p in parts}
    added: List[str] = []
    for d in dirs:
        s = str(d)
        norm = os.path.normcase(s)
        if d.is_dir() and norm not in existing_norm:
            existing_norm.add(norm)
            added.append(s)
    if added:
        new_path = os.pathsep.join(added + parts)
        os.environ["PATH"] = new_path
        return new_path
    return current


def find_bundled_opus() -> Optional[str]:
    for bdir in get_bundled_bin_dirs():
        for name in _OPUS_CANDIDATE_NAMES:
            cand = bdir / name
            if cand.is_file():
                return str(cand)
    return None


def find_opus() -> Optional[str]:
    env_opus = (os.getenv("RESONANCE_OPUS_PATH") or "").strip()
    if env_opus and Path(env_opus).is_file():
        return env_opus
    bundled = find_bundled_opus()
    if bundled:
        return bundled
    found = ctypes.util.find_library("opus")
    if found:
        return found
    for fallback in (
        "/opt/homebrew/lib/libopus.dylib",
        "/usr/local/lib/libopus.dylib",
        "/usr/lib/x86_64-linux-gnu/libopus.so.0",
        "/usr/lib/aarch64-linux-gnu/libopus.so.0",
        "/usr/lib/libopus.so.0",
    ):
        if Path(fallback).is_file():
            return fallback
    return None


def prepare_bundled_env(data_root: Optional[Path] = None) -> Dict[str, str]:
    """
    Prepend bundled bin/ and on-demand runtimes/bin/ to PATH, and export RESONANCE_OPUS_PATH
    so FFmpeg, FFprobe, Deno, and Opus resolve cleanly across Docker, CLI, and desktop builds.
    """
    dirs = list(get_bundled_bin_dirs())
    if data_root is not None:
        rt_bin = Path(data_root) / "runtimes" / "bin"
        rt_bin.mkdir(parents=True, exist_ok=True)
        dirs.append(rt_bin)
        os.environ.setdefault("RESONANCE_RUNTIMES_BIN", str(rt_bin))

    _prepend_path_dirs(dirs)

    opus_path = find_opus()
    if opus_path:
        os.environ.setdefault("RESONANCE_OPUS_PATH", opus_path)

    return {
        "PATH": os.environ.get("PATH", ""),
        "RESONANCE_OPUS_PATH": os.environ.get("RESONANCE_OPUS_PATH", ""),
        "RESONANCE_RUNTIMES_BIN": os.environ.get("RESONANCE_RUNTIMES_BIN", ""),
    }


def find_ffmpeg() -> Optional[str]:
    return shutil.which("ffmpeg")


def find_ffprobe() -> Optional[str]:
    return shutil.which("ffprobe")


def find_js_runtime(data_root: Optional[Path] = None) -> Optional[Tuple[str, str]]:
    """Return (runtime_name, executable_path) for deno or node if available."""
    import sys

    deno_bin_name = "deno.exe" if sys.platform == "win32" else "deno"
    candidates: List[Path] = []
    if data_root is not None:
        candidates.append(Path(data_root) / "runtimes" / "bin" / deno_bin_name)
    env_rt = (os.getenv("RESONANCE_RUNTIMES_BIN") or "").strip()
    if env_rt:
        candidates.append(Path(env_rt) / deno_bin_name)

    for cand in candidates:
        if cand.is_file():
            return "deno", str(cand)

    which_deno = shutil.which("deno")
    if which_deno:
        return "deno", which_deno

    which_node = shutil.which("node")
    if which_node:
        return "node", which_node

    return None


def deno_asset_for_platform() -> Tuple[str, str]:
    import sys

    machine = platform.machine().lower()
    is_arm64 = machine in ("arm64", "aarch64")
    if sys.platform == "win32":
        return "deno-x86_64-pc-windows-msvc.zip", "deno.exe"
    if sys.platform == "darwin":
        arch = "aarch64" if is_arm64 else "x86_64"
        return f"deno-{arch}-apple-darwin.zip", "deno"
    arch = "aarch64" if is_arm64 else "x86_64"
    return f"deno-{arch}-unknown-linux-gnu.zip", "deno"


def ensure_deno_runtime(
    data_root: Optional[Path] = None,
    progress_cb: Optional[Callable[[str], None]] = None,
    timeout: float = 90.0,
) -> Optional[str]:
    """
    Ensure a JavaScript runtime (deno or node) is available for yt-dlp.
    If absent, downloads the official standalone Deno binary into <data_root>/runtimes/bin.
    """
    existing = find_js_runtime(data_root=data_root)
    if existing:
        return existing[1]

    with _DENO_LOCK:
        existing = find_js_runtime(data_root=data_root)
        if existing:
            return existing[1]

        rt_bin = (
            Path(data_root) / "runtimes" / "bin"
            if data_root is not None
            else Path(os.getenv("RESONANCE_RUNTIMES_BIN") or (Path.cwd() / "data" / "runtimes" / "bin"))
        )
        rt_bin.mkdir(parents=True, exist_ok=True)
        asset_name, binary_name = deno_asset_for_platform()
        target_path = rt_bin / binary_name
        download_url = f"https://github.com/denoland/deno/releases/latest/download/{asset_name}"

        if progress_cb:
            progress_cb(f"Downloading Deno JS runtime ({asset_name}) for yt-dlp...")

        with tempfile.TemporaryDirectory(dir=rt_bin) as tmpdir:
            zip_path = Path(tmpdir) / asset_name
            req = urllib.request.Request(download_url, headers={"User-Agent": "Resonance-Runtime-Manager/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp, open(zip_path, "wb") as out_f:
                shutil.copyfileobj(resp, out_f)

            with zipfile.ZipFile(zip_path, "r") as zf:
                member = next(
                    (m for m in zf.namelist() if Path(m).name.lower() == binary_name.lower()),
                    None,
                )
                if not member:
                    raise RuntimeError(f"Deno archive {asset_name} did not contain {binary_name}")
                extracted = Path(tmpdir) / binary_name
                with zf.open(member) as src, open(extracted, "wb") as dst:
                    shutil.copyfileobj(src, dst)

            tmp_final = rt_bin / f".{binary_name}.tmp"
            shutil.move(str(extracted), str(tmp_final))
            if os.name != "nt":
                mode = tmp_final.stat().st_mode
                tmp_final.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            tmp_final.replace(target_path)

        _prepend_path_dirs([rt_bin])
        os.environ.setdefault("RESONANCE_RUNTIMES_BIN", str(rt_bin))
        if progress_cb:
            progress_cb(f"Deno JS runtime installed at {target_path}")
        return str(target_path)


def get_runtime_status(data_root: Optional[Path] = None) -> Dict[str, Any]:
    prepare_bundled_env(data_root=data_root)
    js_rt = find_js_runtime(data_root=data_root)
    return {
        "ffmpeg": find_ffmpeg(),
        "ffprobe": find_ffprobe(),
        "opus": find_opus(),
        "jsRuntime": {"name": js_rt[0], "path": js_rt[1]} if js_rt else None,
        "bundledBinDirs": [str(p) for p in get_bundled_bin_dirs()],
        "hfCacheDir": str((Path(data_root) / "runtimes" / "hf_cache") if data_root else ""),
    }
