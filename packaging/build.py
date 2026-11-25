#!/usr/bin/env python3
"""
Cross-platform build & packaging orchestrator for Resonance.

Produces:
  - Server CLI build (`resonance-server`) -> tar.gz / zip / .deb
  - Desktop App build (`Resonance`)       -> portable zip / Windows setup / macOS .app+.dmg / Linux .deb+.tar.gz
"""
import argparse
import importlib.util
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path
from typing import List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from resonance import __version__  # noqa: E402
from resonance.runtimes import find_ffmpeg, find_ffprobe, find_opus  # noqa: E402


def normalize_version(raw: Optional[str] = None) -> str:
    """Normalize an explicit or env-provided version string, falling back to package version."""
    candidate = (raw if raw is not None else os.getenv("RESONANCE_VERSION", "")).strip()
    if not candidate:
        return __version__
    if candidate.startswith(("v", "V")) and len(candidate) > 1 and candidate[1].isdigit():
        candidate = candidate[1:]
    return candidate or __version__


def _platform_arch_tag() -> str:
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
    if sys.platform == "win32":
        return f"windows-{arch}"
    if sys.platform == "darwin":
        return f"macos-{arch}"
    return f"linux-{arch}"


def _find_windows_discord_opus() -> Optional[str]:
    """Locate libopus DLL bundled inside discord.py[voice] on Windows."""
    if sys.platform != "win32":
        return None
    try:
        spec = importlib.util.find_spec("discord")
        if spec and spec.origin:
            bin_dir = Path(spec.origin).resolve().parent / "bin"
            for name in ("libopus-0.dll", "opus.dll", "libopus.dll"):
                cand = bin_dir / name
                if cand.is_file():
                    return str(cand)
    except Exception:
        pass
    return None


def _stage_native_binaries(stage_dir: Path, *, fetch_missing: bool = False) -> Path:
    """
    Populate staging bin directory with ffmpeg, ffprobe, and libopus so the bundled
    PyInstaller distribution includes native audio/video tooling out of the box.
    """
    stage_dir.mkdir(parents=True, exist_ok=True)

    # 1. Stage FFmpeg + FFprobe
    for tool_name, env_key, finder in (
        ("ffmpeg", "RESONANCE_FFMPEG_BIN", find_ffmpeg),
        ("ffprobe", "RESONANCE_FFPROBE_BIN", find_ffprobe),
    ):
        ext = ".exe" if sys.platform == "win32" else ""
        dest = stage_dir / f"{tool_name}{ext}"
        if dest.is_file():
            continue
        src = (os.getenv(env_key) or "").strip() or finder()
        if src and Path(src).is_file():
            shutil.copy2(src, dest)
            print(f"[stage] Staged {tool_name} from {src}")

    # 2. Stage libopus
    opus_src = (
        (os.getenv("RESONANCE_OPUS_PATH") or "").strip()
        or find_opus()
        or _find_windows_discord_opus()
    )
    if opus_src and Path(opus_src).is_file():
        src_path = Path(opus_src)
        dest_name = src_path.name
        dest = stage_dir / dest_name
        shutil.copy2(src_path, dest)
        # Ensure predictable canonical names alongside versioned symlinks
        if sys.platform == "linux" and dest_name != "libopus.so.0":
            shutil.copy2(src_path, stage_dir / "libopus.so.0")
        elif sys.platform == "darwin" and dest_name != "libopus.0.dylib":
            shutil.copy2(src_path, stage_dir / "libopus.0.dylib")
        elif sys.platform == "win32" and dest_name not in ("libopus-0.dll", "opus.dll"):
            shutil.copy2(src_path, stage_dir / "libopus-0.dll")
        print(f"[stage] Staged libopus from {src_path}")

    # 3. Optional Windows static FFmpeg download fallback if requested and missing
    if fetch_missing and sys.platform == "win32" and not (stage_dir / "ffmpeg.exe").is_file():
        url = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
        print(f"[stage] Downloading Windows FFmpeg static build from {url}...")
        zip_tmp = stage_dir / "ffmpeg-win64.zip"
        req = urllib.request.Request(url, headers={"User-Agent": "Resonance-Builder/1.0"})
        with urllib.request.urlopen(req, timeout=180) as resp, open(zip_tmp, "wb") as out_f:
            shutil.copyfileobj(resp, out_f)
        with zipfile.ZipFile(zip_tmp, "r") as zf:
            for member in zf.namelist():
                base = Path(member).name.lower()
                if base in ("ffmpeg.exe", "ffprobe.exe"):
                    with zf.open(member) as src_f, open(stage_dir / base, "wb") as dst_f:
                        shutil.copyfileobj(src_f, dst_f)
        zip_tmp.unlink(missing_ok=True)

    staged_files = sorted(p.name for p in stage_dir.iterdir() if p.is_file())
    print(f"[stage] Staged binaries ({len(staged_files)}): {', '.join(staged_files) or 'none'}")
    return stage_dir


def _prepare_staged_info_plist(version: str, staging_root: Path) -> Path:
    """Create a staged Info.plist with the resolved build version without dirtying git."""
    template_path = REPO_ROOT / "packaging" / "macos" / "Info.plist"
    staged_path = staging_root / "Info.plist"
    staging_root.mkdir(parents=True, exist_ok=True)
    with open(template_path, "rb") as f:
        data = plistlib.load(f)
    data["CFBundleShortVersionString"] = version
    data["CFBundleVersion"] = version
    with open(staged_path, "wb") as f:
        plistlib.dump(data, f, sort_keys=False)
    return staged_path


def _run_pyinstaller(target: str, stage_dir: Path, *, version: str) -> Path:
    env = dict(os.environ)
    env["RESONANCE_TARGET"] = target
    env["RESONANCE_BIN_STAGE_DIR"] = str(stage_dir)
    env["RESONANCE_VERSION"] = version

    if target == "desktop" and sys.platform == "darwin":
        staged_plist = _prepare_staged_info_plist(version, stage_dir.parent)
        env["RESONANCE_INFO_PLIST"] = str(staged_plist)

    spec_path = REPO_ROOT / "packaging" / "pyinstaller" / "resonance.spec"
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(spec_path)]
    print(f"[build] Running PyInstaller for target={target} version={version}: {' '.join(cmd)}")
    subprocess.run(cmd, cwd=str(REPO_ROOT), env=env, check=True)

    out_name = "Resonance" if target == "desktop" else "resonance-server"
    return REPO_ROOT / "dist" / out_name


def _make_zip(src_dir: Path, zip_path: Path, *, portable_marker: bool = False) -> Path:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        root_name = src_dir.name
        for file_path in src_dir.rglob("*"):
            if file_path.is_file():
                rel = file_path.relative_to(src_dir)
                zf.write(file_path, arcname=str(Path(root_name) / rel))
        if portable_marker:
            zf.writestr(f"{root_name}/.portable", "portable=1\n")
    print(f"[pkg] Created archive: {zip_path}")
    return zip_path


def _make_targz(src_dir: Path, tgz_path: Path, *, portable_marker: bool = False) -> Path:
    tgz_path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tgz_path, "w:gz") as tf:
        tf.add(src_dir, arcname=src_dir.name)
        if portable_marker:
            import io

            info = tarfile.TarInfo(name=f"{src_dir.name}/.portable")
            payload = b"portable=1\n"
            info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))
    print(f"[pkg] Created tarball: {tgz_path}")
    return tgz_path


def _find_iscc() -> Optional[str]:
    found = shutil.which("iscc") or shutil.which("ISCC")
    if found:
        return found
    if sys.platform == "win32":
        for env_var in ("ProgramFiles(x86)", "ProgramFiles"):
            base = os.getenv(env_var)
            if base:
                cand = Path(base) / "Inno Setup 6" / "ISCC.exe"
                if cand.is_file():
                    return str(cand)
    return None


def _package_target(target: str, dist_dir: Path, *, version: str) -> List[Path]:
    artifacts_dir = REPO_ROOT / "dist" / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    plat_tag = _platform_arch_tag()
    produced: List[Path] = []

    if sys.platform == "win32":
        suffix = "-portable.zip" if target == "desktop" else ".zip"
        prefix = "Resonance" if target == "desktop" else "resonance-server"
        out_zip = artifacts_dir / f"{prefix}-{version}-{plat_tag}{suffix}"
        produced.append(_make_zip(dist_dir, out_zip, portable_marker=(target == "desktop")))

        if target == "desktop":
            iscc = _find_iscc()
            iss_file = REPO_ROOT / "packaging" / "windows" / "installer.iss"
            if iscc and iss_file.is_file():
                subprocess.run([iscc, f"/DMyAppVersion={version}", str(iss_file)], check=True)
                setup_exe = artifacts_dir / f"Resonance-{version}-windows-x64-setup.exe"
                if setup_exe.is_file():
                    produced.append(setup_exe)
        return produced

    if sys.platform == "darwin":
        if target == "desktop":
            app_bundle = REPO_ROOT / "dist" / "Resonance.app"
            src = app_bundle if app_bundle.is_dir() else dist_dir
            dmg_path = artifacts_dir / f"Resonance-{version}-{plat_tag}.dmg"
            if app_bundle.is_dir() and shutil.which("hdiutil"):
                subprocess.run(
                    [
                        "hdiutil",
                        "create",
                        "-volname",
                        "Resonance",
                        "-srcfolder",
                        str(app_bundle),
                        "-ov",
                        "-format",
                        "UDZO",
                        str(dmg_path),
                    ],
                    check=True,
                )
                produced.append(dmg_path)
            else:
                tgz = artifacts_dir / f"Resonance-{version}-{plat_tag}.tar.gz"
                produced.append(_make_targz(src, tgz, portable_marker=True))
        else:
            tgz = artifacts_dir / f"resonance-server-{version}-{plat_tag}.tar.gz"
            produced.append(_make_targz(dist_dir, tgz, portable_marker=False))
        return produced

    # Linux (.tar.gz + .deb when dpkg-deb is present)
    is_desktop = target == "desktop"
    name_prefix = "Resonance" if is_desktop else "resonance-server"
    suffix = "-portable.tar.gz" if is_desktop else ".tar.gz"
    tgz = artifacts_dir / f"{name_prefix}-{version}-{plat_tag}{suffix}"
    produced.append(_make_targz(dist_dir, tgz, portable_marker=is_desktop))

    deb_script = REPO_ROOT / "packaging" / "linux" / "build_deb.sh"
    if shutil.which("dpkg-deb") and deb_script.is_file():
        subprocess.run(
            ["bash", str(deb_script), target, str(dist_dir), str(artifacts_dir), version],
            check=True,
        )
        for deb in artifacts_dir.glob(f"{'resonance' if is_desktop else 'resonance-server'}_{version}_*.deb"):
            produced.append(deb)
    return produced


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build & package Resonance CLI Server and Desktop App")
    parser.add_argument("--target", choices=["server", "desktop", "all"], default="all")
    parser.add_argument("--version", default=None, help="Override package version (defaults to RESONANCE_VERSION or resonance.__version__)")
    parser.add_argument("--fetch-native", action="store_true", help="Download static FFmpeg if missing on Windows")
    parser.add_argument("--package", action="store_true", help="Create OS archives (.zip/.tar.gz/.deb/.dmg)")
    parser.add_argument("--stage-only", action="store_true", help="Only stage native binaries without running PyInstaller")
    args = parser.parse_args(argv)

    version = normalize_version(args.version)
    print(f"[build] Resonance packaging version={version} platform={_platform_arch_tag()}")

    stage_dir = _stage_native_binaries(
        REPO_ROOT / "packaging" / ".staging" / "bin",
        fetch_missing=args.fetch_native,
    )
    if args.stage_only:
        return 0

    targets = ["server", "desktop"] if args.target == "all" else [args.target]
    for tgt in targets:
        dist_dir = _run_pyinstaller(tgt, stage_dir, version=version)
        if args.package:
            _package_target(tgt, dist_dir, version=version)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
