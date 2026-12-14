"""Manage a live MiniBiz preview server process synced to the active session DB."""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from w6.freeze import ROOT
from web_chat import runner


def _is_healthy(port: int, timeout: float = 0.6) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/health", timeout=timeout) as response:
            if response.status != 200:
                return False
            payload = json.loads(response.read().decode("utf-8"))
            return payload.get("status") == "ok"
    except (OSError, urllib.error.URLError, ValueError):
        return False


class LiveMiniBizPreview:
    """Thread-safe lifecycle manager for one live MiniBiz preview subprocess."""

    def __init__(self):
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._port: int | None = None
        self._db_path: Path | None = None
        self._log_handle = None

    def ensure_running(self, db_path: Path) -> dict:
        """Start or reuse a live MiniBiz server bound to ``db_path``."""
        target = Path(db_path).resolve()
        with self._lock:
            runner.ensure_session_db(target)
            if (
                self._proc is not None
                and self._proc.poll() is None
                and self._db_path == target
                and self._port is not None
                and _is_healthy(self._port)
            ):
                return {
                    "url": f"http://127.0.0.1:{self._port}",
                    "port": self._port,
                    "db_path": str(target),
                }

            self._stop_locked()

            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]

            log_dir = Path(runner.RUNS_DIR)
            log_dir.mkdir(parents=True, exist_ok=True)
            log_handle = (log_dir / "preview.log").open("a", encoding="utf-8")

            try:
                proc = subprocess.Popen(
                    [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                    cwd=ROOT,
                    env={**os.environ, "MINIBIZ_DB_PATH": str(target)},
                    stdout=log_handle,
                    stderr=log_handle,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception:
                log_handle.close()
                raise

            self._proc = proc
            self._port = port
            self._db_path = target
            self._log_handle = log_handle

            deadline = time.monotonic() + 20.0
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    self._stop_locked()
                    raise RuntimeError("MiniBiz preview process exited unexpectedly; see preview.log")
                if _is_healthy(port, timeout=0.5):
                    return {
                        "url": f"http://127.0.0.1:{port}",
                        "port": port,
                        "db_path": str(target),
                    }
                time.sleep(0.1)

            self._stop_locked()
            raise RuntimeError("MiniBiz preview server startup timeout")

    def stop(self, db_path: Path | None = None) -> None:
        """Stop the preview server if running (or only if bound to ``db_path``)."""
        target = Path(db_path).resolve() if db_path is not None else None
        with self._lock:
            if target is not None and self._db_path != target:
                return
            self._stop_locked()

    def _stop_locked(self) -> None:
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                if proc.poll() is None:
                    proc.kill()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass

        if self._log_handle is not None:
            try:
                self._log_handle.close()
            except OSError:
                pass

        self._proc = None
        self._port = None
        self._db_path = None
        self._log_handle = None

    def status(self) -> dict:
        """Return current preview server state without spawning a process."""
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None and self._port is not None
            return {
                "running": running,
                "url": f"http://127.0.0.1:{self._port}" if running else None,
                "port": self._port if running else None,
                "db_path": str(self._db_path) if running and self._db_path else None,
            }
