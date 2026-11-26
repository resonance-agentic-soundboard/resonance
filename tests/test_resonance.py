import importlib.util
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

HAS_FASTAPI = importlib.util.find_spec("fastapi") is not None
HAS_HTTPX = importlib.util.find_spec("httpx") is not None
HAS_WEBSOCKETS = importlib.util.find_spec("websockets") is not None
HAS_PYDANTIC = importlib.util.find_spec("pydantic") is not None
HAS_UVICORN = importlib.util.find_spec("uvicorn") is not None


def _load_packaging_module(script_name: str):
    """Load local packaging/<script_name>.py by path without shadowing PyPI's `packaging` package."""
    module_key = f"_resonance_packaging_{script_name}"
    if module_key in sys.modules:
        return sys.modules[module_key]
    script_path = REPO_ROOT / "packaging" / f"{script_name}.py"
    spec = importlib.util.spec_from_file_location(module_key, script_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load packaging script at {script_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_key] = module
    spec.loader.exec_module(module)
    return module


class TestResonancePaths(unittest.TestCase):
    def test_resolve_data_root_precedence(self) -> None:
        from resonance.paths import ServiceDirs, resolve_data_root

        with tempfile.TemporaryDirectory() as tmp:
            explicit = Path(tmp) / "custom_data"
            self.assertEqual(resolve_data_root(str(explicit), app_mode="cli"), explicit.resolve())

            env_dir = Path(tmp) / "env_data"
            with patch.dict(os.environ, {"RESONANCE_DATA_DIR": str(env_dir)}, clear=False):
                self.assertEqual(resolve_data_root(None, app_mode="desktop"), env_dir.resolve())

            dirs = ServiceDirs.from_root(explicit)
            dirs.ensure_all()
            self.assertTrue(dirs.bot.is_dir())
            self.assertTrue(dirs.agent.is_dir())
            self.assertTrue(dirs.videology.is_dir())
            self.assertTrue(dirs.runtimes_bin.is_dir())
            self.assertTrue(dirs.hf_cache.is_dir())
            self.assertTrue(dirs.logs.is_dir())
            self.assertEqual(dirs.desktop_config, explicit.resolve() / "desktop_config.json")


class TestResonanceRuntimes(unittest.TestCase):
    def test_prepare_bundled_env_and_opus_detection(self) -> None:
        from resonance.runtimes import deno_asset_for_platform, find_js_runtime, find_opus, prepare_bundled_env

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rt_bin = root / "runtimes" / "bin"
            rt_bin.mkdir(parents=True, exist_ok=True)
            fake_opus = root / "libopus.so.0"
            fake_opus.write_bytes(b"ELF")

            deno_name = "deno.exe" if sys.platform == "win32" else "deno"
            fake_deno = rt_bin / deno_name
            fake_deno.write_bytes(b"deno")

            with patch.dict(os.environ, {"RESONANCE_OPUS_PATH": str(fake_opus)}, clear=False):
                out = prepare_bundled_env(data_root=root)
                self.assertEqual(out["RESONANCE_OPUS_PATH"], str(fake_opus))
                self.assertIn(str(rt_bin), out["PATH"])
                self.assertEqual(find_opus(), str(fake_opus))

            js = find_js_runtime(data_root=root)
            self.assertIsNotNone(js)
            self.assertEqual(js[0], "deno")
            self.assertEqual(js[1], str(fake_deno))

        asset, binary = deno_asset_for_platform()
        self.assertTrue(asset.endswith(".zip"))
        self.assertTrue(binary.startswith("deno"))


class TestResonanceSupervisorAndParsers(unittest.TestCase):
    def test_supervisor_log_and_worker_cmd(self) -> None:
        from resonance.paths import ServiceDirs
        from resonance.supervisor import ResonanceSupervisor

        with tempfile.TemporaryDirectory() as tmp:
            dirs = ServiceDirs.from_root(Path(tmp))
            sup = ResonanceSupervisor(
                dirs=dirs,
                bot_port=9101,
                agent_port=9102,
                videology_port=9103,
                app_mode="cli",
                use_color=False,
            )
            cmd = sup._build_worker_cmd(sup.workers["bot"])
            self.assertIn("--worker", cmd)
            self.assertIn("bot", cmd)
            self.assertIn("9101", cmd)
            self.assertIn("--app-mode", cmd)
            self.assertIn("cli", cmd)

            buf = io.StringIO()
            with redirect_stdout(buf):
                sup.log("AGENT", "Ready for voice input")
            line = buf.getvalue()
            self.assertIn("[AGENT    ]", line)
            self.assertIn("Ready for voice input", line)

            # Fallback file write when stdout is None (GUI console=False builds)
            with patch.object(sys, "stdout", None):
                sup.log("SHELL", "GUI fallback log line")
            log_file = dirs.logs / "resonance.log"
            self.assertTrue(log_file.is_file())
            self.assertIn("GUI fallback log line", log_file.read_text(encoding="utf-8"))

    def test_desktop_logging_setup_writes_to_data_logs_dir(self) -> None:
        import logging
        from resonance.logging_setup import setup_desktop_logging

        orig_stdout, orig_stderr = sys.stdout, sys.stderr
        orig_excepthook = sys.excepthook
        root_logger = logging.getLogger()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                logs_dir = Path(tmp) / "logs"
                log_path = setup_desktop_logging(logs_dir, tee_stdio=True)
                self.assertEqual(log_path, (logs_dir / "resonance.log").resolve())
                print("Desktop boot test line")
                sys.stdout.flush()
                content = log_path.read_text(encoding="utf-8")
                self.assertIn("Desktop boot test line", content)
        finally:
            sys.stdout, sys.stderr = orig_stdout, orig_stderr
            sys.excepthook = orig_excepthook
            for h in list(root_logger.handlers):
                if getattr(h, "_resonance_desktop_handler", False):
                    root_logger.removeHandler(h)
                    h.close()

    @unittest.skipUnless(HAS_FASTAPI and HAS_HTTPX and HAS_WEBSOCKETS and HAS_UVICORN, "server stack deps required")
    def test_cli_and_desktop_parsers_and_macos_tray_guard(self) -> None:
        from resonance.cli import build_parser
        from resonance.desktop import _should_use_pystray, build_desktop_parser

        cli_args = build_parser().parse_args(["--host", "127.0.0.1", "--port", "9000", "--no-agent"])
        self.assertEqual(cli_args.host, "127.0.0.1")
        self.assertEqual(cli_args.port, 9000)
        self.assertTrue(cli_args.no_agent)
        self.assertFalse(cli_args.no_bot)

        desk_args = build_desktop_parser().parse_args(["--remote", "http://10.0.0.5:8440", "--no-tray"])
        self.assertEqual(desk_args.remote, "http://10.0.0.5:8440")
        self.assertTrue(desk_args.no_tray)

        self.assertFalse(_should_use_pystray(False, platform_name="darwin"))
        self.assertTrue(_should_use_pystray(False, platform_name="win32"))
        self.assertTrue(_should_use_pystray(False, platform_name="linux"))
        self.assertFalse(_should_use_pystray(True, platform_name="win32"))

    def test_pyinstaller_entry_scripts_avoid_relative_imports(self) -> None:
        import subprocess

        for rel_path in ("resonance/desktop.py", "resonance/cli.py"):
            source = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
            for line in source.splitlines():
                stripped = line.strip()
                self.assertFalse(
                    stripped.startswith("from ."),
                    f"{rel_path} must use absolute imports for PyInstaller __main__ compatibility: {stripped}",
                )

        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "resonance" / "desktop.py"), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"desktop.py --help failed: {proc.stderr}")
        self.assertIn("Resonance Standalone Desktop App", proc.stdout)


@unittest.skipUnless(HAS_PYDANTIC, "pydantic required for videology_app.extractor")
class TestVideologyJsRuntimeCommand(unittest.TestCase):
    def test_build_ytdlp_cmd_includes_js_runtime(self) -> None:
        vid_root = REPO_ROOT / "modules" / "videology"
        if str(vid_root) not in sys.path:
            sys.path.insert(0, str(vid_root))
        from videology_app import extractor

        with patch.object(extractor, "_resolve_ytdlp_js_runtime", return_value=("deno", "/tmp/deno")):
            cmd = extractor.build_ytdlp_cmd("--dump-json", "https://example.com")
            self.assertEqual(cmd[:3], ["yt-dlp", "--js-runtimes", "deno:/tmp/deno"])
            self.assertEqual(cmd[3:], ["--dump-json", "https://example.com"])


@unittest.skipUnless(
    HAS_FASTAPI and HAS_HTTPX and HAS_WEBSOCKETS and HAS_PYDANTIC,
    "gateway deps (fastapi, httpx, websockets, pydantic) required",
)
class TestGatewayRoutes(unittest.TestCase):
    def test_gateway_routes_and_shell_status(self) -> None:
        from resonance.gateway import create_gateway_app
        from resonance.paths import ServiceDirs

        with tempfile.TemporaryDirectory() as tmp:
            dirs = ServiceDirs.from_root(Path(tmp))
            dirs.ensure_all()
            app = create_gateway_app(dirs=dirs, app_mode="desktop")
            paths = {getattr(r, "path", None) for r in app.routes}
            expected = {
                "/api/shell/status",
                "/api/shell/mode",
                "/api/shell/runtimes/deno",
                "/proxy/{service}/{subpath:path}",
                "/api/bot/{subpath:path}",
                "/api/agent/{subpath:path}",
                "/api/videology/{subpath:path}",
                "/ws/{subpath:path}",
            }
            self.assertTrue(expected.issubset(paths), f"Missing gateway routes: {expected - paths}")


class TestDockerHttpsGateway(unittest.TestCase):
    def test_nginx_conf_tls_and_proxy_routes(self) -> None:
        nginx_conf = (REPO_ROOT / "web" / "nginx.conf").read_text(encoding="utf-8")
        self.assertIn("listen 443 ssl;", nginx_conf)
        self.assertIn("ssl_certificate     /etc/nginx/certs/resonance.crt;", nginx_conf)
        self.assertIn("ssl_certificate_key /etc/nginx/certs/resonance.key;", nginx_conf)
        self.assertIn("error_page 497 =301 https://$http_host$request_uri;", nginx_conf)
        self.assertIn("location = /api/shell/status", nginx_conf)
        self.assertIn('"appMode":"docker"', nginx_conf)
        self.assertIn("location /proxy/bot/", nginx_conf)
        self.assertIn("location /proxy/agent/", nginx_conf)
        self.assertIn("location /proxy/videology/", nginx_conf)

    def test_compose_and_entrypoint_tls_wiring(self) -> None:
        compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("context: ./web", compose)
        self.assertIn('"${WEB_PORT:-8440}:443"', compose)
        self.assertIn("./data/certs:/etc/nginx/certs", compose)
        self.assertIn("TLS_HOSTS=${TLS_HOSTS:-}", compose)

        entrypoint = REPO_ROOT / "web" / "docker-entrypoint.sh"
        self.assertTrue(entrypoint.is_file())
        content = entrypoint.read_text(encoding="utf-8")
        self.assertIn("subjectAltName = @alt_names", content)
        self.assertIn("chmod 600", content)


class TestPackagingAndReleaseConfig(unittest.TestCase):
    def test_gitmodules_uses_relative_urls(self) -> None:
        release_check = _load_packaging_module("release_check")
        expected_submodules = release_check.EXPECTED_SUBMODULES
        parse_gitmodules = release_check.parse_gitmodules
        validate_gitmodules = release_check.validate_gitmodules

        gitmodules_path = REPO_ROOT / ".gitmodules"
        entries = parse_gitmodules(gitmodules_path)
        self.assertEqual(set(entries.keys()), set(expected_submodules.keys()))
        self.assertEqual(validate_gitmodules(gitmodules_path), [])

    def test_build_version_normalization_and_staged_info_plist(self) -> None:
        import plistlib

        build_mod = _load_packaging_module("build")
        _prepare_staged_info_plist = build_mod._prepare_staged_info_plist
        normalize_version = build_mod.normalize_version
        from resonance import __version__

        self.assertEqual(normalize_version("v1.4.2"), "1.4.2")
        self.assertEqual(normalize_version("V2.0.0-rc1"), "2.0.0-rc1")
        self.assertEqual(normalize_version("  1.3.5 "), "1.3.5")
        self.assertEqual(normalize_version(""), __version__)

        with tempfile.TemporaryDirectory() as tmp:
            staged = _prepare_staged_info_plist("1.9.0-beta1", Path(tmp))
            self.assertTrue(staged.is_file())
            with open(staged, "rb") as f:
                plist_data = plistlib.load(f)
            self.assertEqual(plist_data["CFBundleShortVersionString"], "1.9.0-beta1")
            self.assertEqual(plist_data["CFBundleVersion"], "1.9.0-beta1")

    def test_workflow_defines_dual_macos_and_release_job(self) -> None:
        wf = (REPO_ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
        self.assertIn("macos-latest", wf)
        self.assertIn("macos-15-intel", wf)
        self.assertIn("secrets.SUBMODULE_TOKEN || github.token", wf)
        self.assertIn("softprops/action-gh-release@v3", wf)
        self.assertIn("SHA256SUMS.txt", wf)

    def test_macos_plist_and_macho_relocation_helpers(self) -> None:
        import plistlib

        with open(REPO_ROOT / "packaging" / "macos" / "Info.plist", "rb") as f:
            plist_data = plistlib.load(f)
        self.assertEqual(plist_data.get("CFBundleExecutable"), "Resonance")
        self.assertEqual(plist_data.get("CFBundleIconFile"), "resonance.icns")
        ats = plist_data.get("NSAppTransportSecurity", {})
        self.assertTrue(ats.get("NSAllowsLocalNetworking"))

        self.assertTrue((REPO_ROOT / "packaging" / "icons" / "resonance.png").is_file())
        self.assertTrue((REPO_ROOT / "packaging" / "icons" / "resonance.ico").is_file())
        icns_path = REPO_ROOT / "packaging" / "icons" / "resonance.icns"
        self.assertTrue(icns_path.is_file())
        self.assertEqual(icns_path.read_bytes()[:4], b"icns")
        self.assertTrue((REPO_ROOT / "web" / "favicon.png").is_file())

        build_mod = _load_packaging_module("build")
        otool_sample = (
            "/opt/homebrew/bin/ffmpeg:\n"
            "\t/opt/homebrew/opt/ffmpeg/lib/libavcodec.61.dylib (compatibility version 61.0.0, current version 61.19.101)\n"
            "\t/usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1351.0.0)\n"
            "\t/System/Library/Frameworks/CoreFoundation.framework/Versions/A/CoreFoundation (compatibility version 150.0.0)\n"
        )
        deps = build_mod._parse_otool_deps(otool_sample)
        self.assertEqual(
            deps,
            [
                "/opt/homebrew/opt/ffmpeg/lib/libavcodec.61.dylib",
                "/usr/lib/libSystem.B.dylib",
                "/System/Library/Frameworks/CoreFoundation.framework/Versions/A/CoreFoundation",
            ],
        )
        self.assertFalse(build_mod._is_macos_system_dep("/opt/homebrew/opt/ffmpeg/lib/libavcodec.61.dylib"))
        self.assertTrue(build_mod._is_macos_system_dep("/usr/lib/libSystem.B.dylib"))
        self.assertTrue(build_mod._is_macos_system_dep("@loader_path/libavcodec.61.dylib"))

        with tempfile.TemporaryDirectory() as tmp:
            origin = Path(tmp) / "origin"
            origin.mkdir()
            sibling = origin / "libsibling.dylib"
            sibling.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 16)
            self.assertTrue(build_mod._is_macho_file(sibling))
            resolved = build_mod._resolve_macos_dep_source("@loader_path/libsibling.dylib", origin)
            self.assertEqual(resolved, sibling)


if __name__ == "__main__":
    unittest.main()
