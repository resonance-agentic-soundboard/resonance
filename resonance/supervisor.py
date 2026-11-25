import asyncio
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from .logging_setup import append_log_line
from .paths import ServiceDirs, get_resource_root, is_frozen
from .runtimes import get_runtime_status, prepare_bundled_env

_ANSI = {
    "reset": "\033[0m",
    "dim": "\033[2m",
    "SHELL": "\033[36m",
    "BOT": "\033[34m",
    "AGENT": "\033[35m",
    "VIDEOLOGY": "\033[33m",
    "ERR": "\033[31m",
    "OK": "\033[32m",
}


@dataclass
class ManagedWorker:
    name: str
    port: int
    enabled: bool = True
    process: Optional[subprocess.Popen] = None
    started_at: Optional[float] = None
    last_exit_code: Optional[int] = None
    restarts: int = 0
    _reader_threads: List[threading.Thread] = field(default_factory=list)


class ResonanceSupervisor:
    """
    Supervises the Bot (:8443), Agent (:8444), and Videology (:8445) workers,
    streaming prefixed logs to the terminal like whisper.cpp.
    """

    def __init__(
        self,
        *,
        dirs: ServiceDirs,
        worker_host: str = "127.0.0.1",
        bot_port: int = 8443,
        agent_port: int = 8444,
        videology_port: int = 8445,
        enable_bot: bool = True,
        enable_agent: bool = True,
        enable_videology: bool = True,
        env_file: Optional[str] = None,
        app_mode: str = "cli",
        use_color: Optional[bool] = None,
    ) -> None:
        self.dirs = dirs
        self.worker_host = worker_host
        self.bot_port = bot_port
        self.agent_port = agent_port
        self.videology_port = videology_port
        self.env_file = env_file
        self.app_mode = app_mode
        self.use_color = bool(sys.stdout and sys.stdout.isatty()) if use_color is None else use_color
        self._lock = threading.Lock()
        self._stopping = False

        self.workers: Dict[str, ManagedWorker] = {
            "bot": ManagedWorker(name="bot", port=bot_port, enabled=enable_bot),
            "agent": ManagedWorker(name="agent", port=agent_port, enabled=enable_agent),
            "videology": ManagedWorker(name="videology", port=videology_port, enabled=enable_videology),
        }

    def log(self, tag: str, msg: str, *, is_err: bool = False) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        upper = tag.upper()
        if self.use_color:
            color = _ANSI["ERR"] if is_err else _ANSI.get(upper, _ANSI["SHELL"])
            prefix = f"{_ANSI['dim']}{ts}{_ANSI['reset']} {color}[{upper:<9}]{_ANSI['reset']}"
        else:
            prefix = f"{ts} [{upper:<9}]"
        line = f"{prefix} {msg.rstrip()}\n"
        stream = sys.stderr if is_err else sys.stdout
        if stream is not None:
            try:
                stream.write(line)
                stream.flush()
                return
            except Exception:
                pass
        append_log_line(self.dirs.logs / "resonance.log", line)

    def _build_worker_cmd(self, worker: ManagedWorker) -> List[str]:
        if is_frozen():
            base = [sys.executable]
        else:
            base = [sys.executable, "-m", "resonance"]
        cmd = base + [
            "--worker",
            worker.name,
            "--host",
            self.worker_host,
            "--port",
            str(worker.port),
            "--bot-port",
            str(self.bot_port),
            "--agent-port",
            str(self.agent_port),
            "--videology-port",
            str(self.videology_port),
            "--data-dir",
            str(self.dirs.root),
            "--app-mode",
            self.app_mode,
        ]
        if self.env_file:
            cmd.extend(["--env-file", self.env_file])
        return cmd

    def _spawn_reader(self, worker: ManagedWorker, pipe, *, is_err: bool) -> None:
        def _pump() -> None:
            try:
                for line in iter(pipe.readline, ""):
                    clean = line.rstrip("\r\n")
                    if clean:
                        self.log(worker.name, clean, is_err=is_err)
            except Exception:
                pass
            finally:
                try:
                    pipe.close()
                except Exception:
                    pass

        t = threading.Thread(target=_pump, name=f"log-{worker.name}", daemon=True)
        t.start()
        worker._reader_threads.append(t)

    def start_worker(self, name: str) -> bool:
        worker = self.workers.get(name)
        if not worker or not worker.enabled:
            return False

        with self._lock:
            if worker.process and worker.process.poll() is None:
                return True

            self.dirs.ensure_all()
            prepare_bundled_env(data_root=self.dirs.root)
            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            env["RESONANCE_DATA_ROOT"] = str(self.dirs.root)
            if not is_frozen():
                res_root = str(get_resource_root())
                existing_pp = env.get("PYTHONPATH", "")
                env["PYTHONPATH"] = f"{res_root}{os.pathsep}{existing_pp}" if existing_pp else res_root

            cmd = self._build_worker_cmd(worker)
            creationflags = 0
            if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
                creationflags = subprocess.CREATE_NO_WINDOW

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                cwd=str(get_resource_root()),
                creationflags=creationflags,
            )
            worker.process = proc
            worker.started_at = time.time()
            worker.last_exit_code = None
            worker._reader_threads.clear()
            if proc.stdout is not None:
                self._spawn_reader(worker, proc.stdout, is_err=False)
            if proc.stderr is not None:
                self._spawn_reader(worker, proc.stderr, is_err=False)
            self.log("SHELL", f"Started {name} worker (PID {proc.pid}) on :{worker.port}")
            return True

    def start_all(self) -> None:
        self._stopping = False
        for name in ("bot", "agent", "videology"):
            if self.workers[name].enabled:
                self.start_worker(name)

    def stop_worker(self, name: str, timeout: float = 5.0) -> None:
        worker = self.workers.get(name)
        if not worker:
            return
        with self._lock:
            proc = worker.process
            if not proc:
                return
            if proc.poll() is not None:
                worker.last_exit_code = proc.returncode
                worker.process = None
                return
            self.log("SHELL", f"Stopping {name} worker (PID {proc.pid})...")
            try:
                proc.terminate()
            except Exception:
                pass

        deadline = time.monotonic() + timeout
        while proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)

        if proc.poll() is None:
            self.log("SHELL", f"Force killing {name} worker (PID {proc.pid})", is_err=True)
            try:
                proc.kill()
                proc.wait(timeout=2.0)
            except Exception:
                pass

        with self._lock:
            worker.last_exit_code = proc.returncode
            worker.process = None

    def stop_all(self) -> None:
        self._stopping = True
        for name in ("agent", "videology", "bot"):
            self.stop_worker(name)

    def any_running(self) -> bool:
        for w in self.workers.values():
            if w.process and w.process.poll() is None:
                return True
        return False

    def status_snapshot(self) -> Dict[str, object]:
        workers_info = {}
        for name, w in self.workers.items():
            running = bool(w.process and w.process.poll() is None)
            if w.process and w.process.poll() is not None:
                w.last_exit_code = w.process.returncode
            workers_info[name] = {
                "enabled": w.enabled,
                "running": running,
                "pid": w.process.pid if running and w.process else None,
                "port": w.port,
                "lastExitCode": w.last_exit_code,
                "uptimeSec": round(time.time() - w.started_at, 1) if (running and w.started_at) else 0.0,
            }
        return {
            "dataRoot": str(self.dirs.root),
            "appMode": self.app_mode,
            "workers": workers_info,
            "runtimes": get_runtime_status(data_root=self.dirs.root),
        }

    async def monitor_loop(self) -> None:
        while not self._stopping:
            await asyncio.sleep(2.0)
            for name, w in self.workers.items():
                if not w.enabled or self._stopping:
                    continue
                if w.process is not None and w.process.poll() is not None:
                    code = w.process.returncode
                    w.last_exit_code = code
                    w.process = None
                    if not self._stopping:
                        w.restarts += 1
                        self.log(
                            "SHELL",
                            f"Worker '{name}' exited with code {code}; restarting (attempt #{w.restarts})...",
                            is_err=True,
                        )
                        await asyncio.sleep(min(5.0, 1.0 * w.restarts))
                        if not self._stopping:
                            self.start_worker(name)
