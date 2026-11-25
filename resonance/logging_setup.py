import logging
import sys
import threading
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional, TextIO


class _TeeTextStream:
    """Thread-safe text stream that mirrors writes to an optional original stream and a log file."""

    def __init__(self, primary: Optional[TextIO], log_stream: TextIO, lock: threading.Lock) -> None:
        self._primary = primary
        self._log_stream = log_stream
        self._lock = lock
        self.encoding = getattr(primary, "encoding", None) or "utf-8"

    def write(self, data: str) -> int:
        if not data:
            return 0
        text = data if isinstance(data, str) else str(data)
        with self._lock:
            if self._primary is not None:
                try:
                    self._primary.write(text)
                except Exception:
                    pass
            try:
                self._log_stream.write(text)
                self._log_stream.flush()
            except Exception:
                pass
        return len(text)

    def flush(self) -> None:
        with self._lock:
            if self._primary is not None:
                try:
                    self._primary.flush()
                except Exception:
                    pass
            try:
                self._log_stream.flush()
            except Exception:
                pass

    def isatty(self) -> bool:
        if self._primary is not None:
            try:
                return bool(self._primary.isatty())
            except Exception:
                pass
        return False

    def fileno(self) -> int:
        if self._primary is not None and hasattr(self._primary, "fileno"):
            return self._primary.fileno()
        raise OSError("Tee stream has no underlying file descriptor")

    def reconfigure(self, *args, **kwargs) -> None:
        if self._primary is not None and hasattr(self._primary, "reconfigure"):
            try:
                self._primary.reconfigure(*args, **kwargs)
            except Exception:
                pass


def append_log_line(log_path: Path, line: str) -> None:
    """Best-effort fallback writer for appending a single log line directly to disk."""
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8", errors="replace") as fh:
            fh.write(line.rstrip("\r\n") + "\n")
    except Exception:
        pass


def setup_desktop_logging(
    logs_dir: Path,
    *,
    filename: str = "resonance.log",
    tee_stdio: bool = True,
) -> Path:
    """
    Configure rotating file logging inside `<data_root>/logs/<filename>` and capture
    stdout, stderr, Python logging, and uncaught main/thread exceptions so GUI app
    bundles always leave diagnostics on disk.
    """
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = (logs_dir / filename).resolve()

    root_logger = logging.getLogger()
    for existing in list(root_logger.handlers):
        if getattr(existing, "_resonance_desktop_handler", False):
            root_logger.removeHandler(existing)
            try:
                existing.close()
            except Exception:
                pass

    handler = RotatingFileHandler(
        log_path,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    )
    handler._resonance_desktop_handler = True  # type: ignore[attr-defined]
    root_logger.addHandler(handler)
    if root_logger.level == logging.NOTSET or root_logger.level > logging.INFO:
        root_logger.setLevel(logging.INFO)

    if tee_stdio and handler.stream is not None:
        lock = threading.Lock()
        if not isinstance(sys.stdout, _TeeTextStream):
            sys.stdout = _TeeTextStream(sys.stdout, handler.stream, lock)  # type: ignore[assignment]
        if not isinstance(sys.stderr, _TeeTextStream):
            sys.stderr = _TeeTextStream(sys.stderr, handler.stream, lock)  # type: ignore[assignment]

    def _log_excepthook(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            return
        formatted = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        append_log_line(log_path, f"UNHANDLED EXCEPTION:\n{formatted}")
        try:
            sys.stderr.write(formatted)
            sys.stderr.flush()
        except Exception:
            pass

    def _threading_excepthook(args) -> None:
        formatted = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        thread_name = getattr(args.thread, "name", "unknown")
        append_log_line(log_path, f"UNHANDLED THREAD EXCEPTION ({thread_name}):\n{formatted}")

    sys.excepthook = _log_excepthook
    if hasattr(threading, "excepthook"):
        threading.excepthook = _threading_excepthook

    return log_path
