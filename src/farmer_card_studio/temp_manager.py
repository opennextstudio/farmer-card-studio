"""Temporary workspace manager that deletes session files on cancel, error, and exit."""

from __future__ import annotations

import atexit
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Optional

from farmer_card_studio.logging_utils import get_logger

_log = get_logger("temp")


class TempSessionManager:
    """Owns a private temporary directory for rendered pages and OCR crops."""

    def __init__(self, prefix: str = "fcs_session_") -> None:
        self._prefix = prefix
        self._lock = threading.Lock()
        self._base_dir: Optional[Path] = None
        atexit.register(self.cleanup)

    def ensure_dir(self) -> Path:
        with self._lock:
            if self._base_dir is None or not self._base_dir.exists():
                self._base_dir = Path(tempfile.mkdtemp(prefix=self._prefix))
            return self._base_dir

    def create_subdir(self, name: str) -> Path:
        safe = "".join(ch for ch in name if ch.isalnum() or ch in ("_", "-")) or "work"
        root = self.ensure_dir()
        path = root / safe
        path.mkdir(parents=True, exist_ok=True)
        return path

    def make_temp_file(self, suffix: str = ".png", subdir: str = "work") -> Path:
        folder = self.create_subdir(subdir)
        fd, name = tempfile.mkstemp(prefix="tmp_", suffix=suffix, dir=str(folder))
        import os

        os.close(fd)
        return Path(name)

    def clear_subdir(self, name: str) -> None:
        with self._lock:
            if self._base_dir is None:
                return
            path = self._base_dir / name
            if path.exists():
                shutil.rmtree(path, ignore_errors=True)

    def cleanup(self) -> None:
        with self._lock:
            if self._base_dir is not None and self._base_dir.exists():
                try:
                    shutil.rmtree(self._base_dir, ignore_errors=True)
                    _log.debug("Temporary session directory removed")
                except OSError:
                    _log.warning("Failed to remove temporary session directory")
            self._base_dir = None
