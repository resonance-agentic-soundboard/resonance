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
import struct
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional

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


_MACHO_MAGICS = (
    b"\xfe\xed\xfa\xce",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
    b"\xbe\xba\xfe\xca",
)


def _is_macho_file(path: Path) -> bool:
    if not path.is_file() or path.is_symlink():
        return False
    try:
        with open(path, "rb") as fh:
            header = fh.read(4)
        return header in _MACHO_MAGICS
    except OSError:
        return False


def _is_macos_system_dep(dep_path: str) -> bool:
    return dep_path.startswith(
        (
            "/System/",
            "/usr/lib/",
            "@loader_path/",
            "@executable_path/",
            "@rpath/",
        )
    )


def _parse_otool_deps(otool_output: str) -> List[str]:
    deps: List[str] = []
    lines = otool_output.splitlines()
    for idx, raw in enumerate(lines):
        stripped = raw.strip()
        if not stripped:
            continue
        if idx == 0 and stripped.endswith(":"):
            continue
        if stripped.endswith(":") and not stripped.startswith("/"):
            continue
        path_part = stripped.split(" (", 1)[0].strip()
        if path_part:
            deps.append(path_part)
    return deps


def _resolve_macos_dep_source(dep: str, origin_dir: Optional[Path]) -> Optional[Path]:
    if dep.startswith(("/System/", "/usr/lib/", "@executable_path/")):
        return None
    if dep.startswith("@loader_path/"):
        rel = dep[len("@loader_path/") :]
        if origin_dir is not None:
            cand = origin_dir / rel
            if cand.is_file():
                return cand
        return None
    if dep.startswith("@rpath/"):
        rel = dep[len("@rpath/") :]
        search_dirs = [origin_dir, Path("/opt/homebrew/lib"), Path("/usr/local/lib")]
        for d in search_dirs:
            if d is not None:
                cand = d / rel
                if cand.is_file():
                    return cand
        return None
    cand = Path(dep)
    return cand if cand.is_file() else None


def _relocate_macos_macho_deps(stage_dir: Path, source_origins: Optional[Dict[str, Path]] = None) -> List[Path]:
    """
    Recursively bundle non-system Homebrew/local dylib dependencies referenced by
    staged macOS binaries (ffmpeg, ffprobe, libopus), rewrite their install names to
    @loader_path/<name>, and ad-hoc sign every staged Mach-O file.
    """
    if sys.platform != "darwin":
        return []
    otool_bin = shutil.which("otool")
    install_name_bin = shutil.which("install_name_tool")
    if not otool_bin or not install_name_bin:
        print("[stage] Warning: otool/install_name_tool unavailable; skipping macOS dylib relocation")
        return []

    origin_map: Dict[Path, Path] = {}
    if source_origins:
        for name, orig_dir in source_origins.items():
            origin_map[(stage_dir / name).resolve()] = orig_dir

    queue: List[Path] = sorted(p for p in stage_dir.iterdir() if _is_macho_file(p))
    processed: set[Path] = set()
    relocated: List[Path] = []

    while queue:
        current = queue.pop(0).resolve()
        if current in processed or not current.is_file():
            continue
        processed.add(current)
        current.chmod(current.stat().st_mode | 0o755)

        res = subprocess.run([otool_bin, "-L", str(current)], capture_output=True, text=True, check=False)
        if res.returncode != 0:
            continue

        deps = _parse_otool_deps(res.stdout)
        if current.suffix in (".dylib", ".so"):
            subprocess.run(
                [install_name_bin, "-id", f"@loader_path/{current.name}", str(current)],
                check=False,
                capture_output=True,
            )

        origin_dir = origin_map.get(current)
        for dep in deps:
            if _is_macos_system_dep(dep) and not dep.startswith(("@loader_path/", "@rpath/")):
                continue
            dep_name = Path(dep).name
            if dep_name == current.name:
                continue

            staged_dep = stage_dir / dep_name
            if not staged_dep.exists():
                dep_src = _resolve_macos_dep_source(dep, origin_dir)
                if dep_src is None:
                    continue
                resolved_src = dep_src.resolve()
                shutil.copy2(resolved_src, staged_dep)
                staged_dep.chmod(staged_dep.stat().st_mode | 0o755)
                origin_map[staged_dep.resolve()] = resolved_src.parent
                queue.append(staged_dep)
                relocated.append(staged_dep)

            if not dep.startswith("@loader_path/"):
                subprocess.run(
                    [install_name_bin, "-change", dep, f"@loader_path/{dep_name}", str(current)],
                    check=False,
                    capture_output=True,
                )

    codesign_bin = shutil.which("codesign")
    if codesign_bin:
        for macho in sorted(p for p in stage_dir.iterdir() if _is_macho_file(p)):
            subprocess.run([codesign_bin, "--force", "--sign", "-", str(macho)], check=True)

    print(f"[stage] Relocated {len(relocated)} macOS dylib dependencies into {stage_dir}")
    return relocated


def _codesign_macos_target(target_path: Path) -> None:
    """Ad-hoc codesign a macOS .app bundle or directory tree and verify its signature."""
    if sys.platform != "darwin" or not target_path.exists():
        return
    codesign_bin = shutil.which("codesign")
    if not codesign_bin:
        print("[sign] Warning: codesign unavailable; skipping macOS signing")
        return

    macho_files = sorted(
        (p for p in target_path.rglob("*") if _is_macho_file(p)),
        key=lambda p: len(p.parts),
        reverse=True,
    )
    for macho in macho_files:
        subprocess.run([codesign_bin, "--force", "--sign", "-", str(macho)], check=True)

    if target_path.suffix == ".app" and target_path.is_dir():
        subprocess.run([codesign_bin, "--force", "--deep", "--sign", "-", str(target_path)], check=True)
        subprocess.run([codesign_bin, "--verify", "--deep", "--strict", "--verbose=2", str(target_path)], check=True)
        print(f"[sign] Ad-hoc signed and verified {target_path}")
    else:
        print(f"[sign] Ad-hoc signed {len(macho_files)} Mach-O binary/library files in {target_path}")


def _stage_native_binaries(stage_dir: Path, *, fetch_missing: bool = False) -> Path:
    """
    Populate staging bin directory with ffmpeg, ffprobe, and libopus so the bundled
    PyInstaller distribution includes native audio/video tooling out of the box.
    """
    stage_dir.mkdir(parents=True, exist_ok=True)
    source_origins: Dict[str, Path] = {}

    # 1. Stage FFmpeg + FFprobe
    for tool_name, env_key, finder in (
        ("ffmpeg", "RESONANCE_FFMPEG_BIN", find_ffmpeg),
        ("ffprobe", "RESONANCE_FFPROBE_BIN", find_ffprobe),
    ):
        ext = ".exe" if sys.platform == "win32" else ""
        dest = stage_dir / f"{tool_name}{ext}"
        src = (os.getenv(env_key) or "").strip() or finder()
        if src and Path(src).is_file():
            resolved_src = Path(src).resolve()
            source_origins[dest.name] = resolved_src.parent
            if not dest.is_file():
                shutil.copy2(resolved_src, dest)
                print(f"[stage] Staged {tool_name} from {src}")

    # 2. Stage libopus
    opus_src = (
        (os.getenv("RESONANCE_OPUS_PATH") or "").strip()
        or find_opus()
        or _find_windows_discord_opus()
    )
    if opus_src and Path(opus_src).is_file():
        src_path = Path(opus_src)
        resolved_opus = src_path.resolve()
        dest_name = src_path.name
        dest = stage_dir / dest_name
        shutil.copy2(resolved_opus, dest)
        source_origins[dest_name] = resolved_opus.parent
        # Ensure predictable canonical names alongside versioned symlinks
        if sys.platform == "linux" and dest_name != "libopus.so.0":
            shutil.copy2(resolved_opus, stage_dir / "libopus.so.0")
        elif sys.platform == "darwin" and dest_name != "libopus.0.dylib":
            shutil.copy2(resolved_opus, stage_dir / "libopus.0.dylib")
            source_origins["libopus.0.dylib"] = resolved_opus.parent
        elif sys.platform == "win32" and dest_name not in ("libopus-0.dll", "opus.dll"):
            shutil.copy2(resolved_opus, stage_dir / "libopus-0.dll")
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

    # 4. On macOS, relocate Homebrew/local dylib dependencies into staging/bin and ad-hoc sign
    if sys.platform == "darwin":
        _relocate_macos_macho_deps(stage_dir, source_origins=source_origins)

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
            _codesign_macos_target(src)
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
            _codesign_macos_target(dist_dir)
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


def _sync_icon_assets(repo_root: Path = REPO_ROOT) -> None:
    """
    If packaging/icons/resonance.png is present and newer than derived icon assets
    (or any derived asset is missing), regenerate resonance.ico, resonance.icns, and
    web/favicon.png using Pillow.
    """
    icons_dir = repo_root / "packaging" / "icons"
    master_png = icons_dir / "resonance.png"
    if not master_png.is_file():
        return

    ico_path = icons_dir / "resonance.ico"
    icns_path = icons_dir / "resonance.icns"
    favicon_path = repo_root / "web" / "favicon.png"
    master_mtime = master_png.stat().st_mtime

    needs_regen = any(
        not p.is_file() or p.stat().st_mtime < master_mtime
        for p in (ico_path, icns_path, favicon_path)
    )
    if not needs_regen:
        return

    try:
        from PIL import Image
    except ImportError:
        return

    with Image.open(master_png) as raw_img:
        base_img = raw_img.convert("RGBA")
        if base_img.size != (1024, 1024):
            side = max(base_img.size)
            canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
            canvas.paste(base_img, ((side - base_img.width) // 2, (side - base_img.height) // 2))
            base_img = canvas.resize((1024, 1024), Image.Resampling.LANCZOS)

        if not ico_path.is_file() or ico_path.stat().st_mtime < master_mtime:
            base_img.save(
                ico_path,
                format="ICO",
                sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
            )

        if not icns_path.is_file() or icns_path.stat().st_mtime < master_mtime:
            icns_chunks = (
                (b"icp4", 16),
                (b"icp5", 32),
                (b"icp6", 64),
                (b"ic07", 128),
                (b"ic08", 256),
                (b"ic09", 512),
                (b"ic10", 1024),
                (b"ic11", 32),
                (b"ic12", 64),
                (b"ic13", 256),
                (b"ic14", 512),
            )
            png_cache: Dict[int, bytes] = {}
            body = bytearray()
            for ostype, size in icns_chunks:
                if size not in png_cache:
                    buf = BytesIO()
                    resized = base_img if size == 1024 else base_img.resize((size, size), Image.Resampling.LANCZOS)
                    resized.save(buf, format="PNG")
                    png_cache[size] = buf.getvalue()
                payload = png_cache[size]
                body.extend(ostype)
                body.extend(struct.pack(">I", 8 + len(payload)))
                body.extend(payload)
            icns_path.write_bytes(b"icns" + struct.pack(">I", 8 + len(body)) + body)

        if not favicon_path.is_file() or favicon_path.stat().st_mtime < master_mtime:
            favicon_path.parent.mkdir(parents=True, exist_ok=True)
            base_img.resize((128, 128), Image.Resampling.LANCZOS).save(favicon_path, format="PNG")

    print("[icons] Synchronized resonance.ico, resonance.icns, and web/favicon.png from resonance.png")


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
    _sync_icon_assets()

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
