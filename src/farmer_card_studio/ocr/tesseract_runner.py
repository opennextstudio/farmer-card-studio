"""Local Tesseract CLI wrapper with offline tessdata discovery and word-box OCR."""

from __future__ import annotations

import csv
import io
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np

from farmer_card_studio.fonts import get_app_root, get_assets_dir
from farmer_card_studio.logging_utils import get_logger

_log = get_logger("ocr.tesseract")


@dataclass
class OcrWord:
    text: str
    left: int
    top: int
    width: int
    height: int
    conf: float
    line_num: int = 0
    block_num: int = 0
    par_num: int = 0

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height


@dataclass
class TesseractStatus:
    available: bool
    executable: str = ""
    version: str = ""
    tessdata_dir: str = ""
    languages: List[str] = None  # type: ignore[assignment]
    error: str = ""

    def __post_init__(self) -> None:
        if self.languages is None:
            self.languages = []

    def has_lang(self, lang: str) -> bool:
        return lang in self.languages


def _creation_flags() -> int:
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0


def find_tesseract_executable() -> Optional[str]:
    """Search bundled directory, PATH, and standard Windows install locations."""
    app_root = get_app_root()
    candidates: List[Path] = [
        app_root / "tesseract" / "tesseract.exe",
        app_root / "tools" / "tesseract" / "tesseract.exe",
        app_root / "tesseract" / "tesseract",
    ]
    if os.name == "nt":
        for env_key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(env_key)
            if base:
                candidates.append(Path(base) / "Tesseract-OCR" / "tesseract.exe")
                if env_key == "LOCALAPPDATA":
                    candidates.append(
                        Path(base) / "Programs" / "Tesseract-OCR" / "tesseract.exe"
                    )
    for c in candidates:
        if c.is_file():
            return str(c)
    return shutil.which("tesseract")


def find_tessdata_dir(executable: Optional[str] = None) -> Optional[str]:
    """Prefer bundled tessdata when populated; never download models."""
    bundled = get_assets_dir() / "tessdata"
    if bundled.is_dir() and any(bundled.glob("*.traineddata")):
        return str(bundled)

    env_dir = os.environ.get("TESSDATA_PREFIX")
    if env_dir and Path(env_dir).is_dir() and any(Path(env_dir).glob("*.traineddata")):
        return env_dir

    if executable:
        exe_parent = Path(executable).resolve().parent
        td = exe_parent / "tessdata"
        if td.is_dir() and any(td.glob("*.traineddata")):
            return str(td)

    for common in (
        Path("/usr/share/tesseract-ocr/5/tessdata"),
        Path("/usr/share/tesseract-ocr/4.00/tessdata"),
        Path("/usr/share/tessdata"),
    ):
        if common.is_dir() and any(common.glob("*.traineddata")):
            return str(common)
    return None


class TesseractRunner:
    """Thin, safe, offline runner around local Tesseract executable."""

    def __init__(
        self,
        executable: Optional[str] = None,
        tessdata_dir: Optional[str] = None,
    ) -> None:
        self.executable = executable or find_tesseract_executable()
        self.tessdata_dir = tessdata_dir or find_tessdata_dir(self.executable)
        self._status_cache: Optional[TesseractStatus] = None

    def _build_env(self) -> dict:
        env = os.environ.copy()
        if self.tessdata_dir:
            env["TESSDATA_PREFIX"] = self.tessdata_dir
        # Avoid thread oversubscription on dual-core cyber-cafe PCs
        env["OMP_THREAD_LIMIT"] = "1"
        return env

    def check_status(self, *, refresh: bool = False) -> TesseractStatus:
        if self._status_cache is not None and not refresh:
            return self._status_cache
        if not self.executable:
            self._status_cache = TesseractStatus(
                available=False,
                error="Tesseract executable not found locally.",
            )
            return self._status_cache
        try:
            ver_proc = subprocess.run(
                [self.executable, "--version"],
                capture_output=True,
                text=True,
                timeout=10,
                env=self._build_env(),
                creationflags=_creation_flags(),
            )
            first_line = (ver_proc.stdout or ver_proc.stderr or "").splitlines()
            version = first_line[0].strip() if first_line else "unknown"

            lang_cmd = [self.executable]
            if self.tessdata_dir:
                lang_cmd.extend(["--tessdata-dir", self.tessdata_dir])
            lang_cmd.append("--list-langs")
            lang_proc = subprocess.run(
                lang_cmd,
                capture_output=True,
                text=True,
                timeout=10,
                env=self._build_env(),
                creationflags=_creation_flags(),
            )
            langs: List[str] = []
            for line in (lang_proc.stdout or "").splitlines():
                line = line.strip()
                if line and not line.lower().startswith("list of available"):
                    langs.append(line)
            self._status_cache = TesseractStatus(
                available=True,
                executable=self.executable,
                version=version,
                tessdata_dir=self.tessdata_dir or "",
                languages=langs,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            self._status_cache = TesseractStatus(
                available=False,
                executable=self.executable or "",
                error=f"{type(exc).__name__}",
            )
        return self._status_cache

    def _encode_png(self, img: np.ndarray) -> bytes:
        ok, buf = cv2.imencode(".png", img)
        if not ok:
            raise RuntimeError("Failed to encode image crop for OCR")
        return buf.tobytes()

    def _run_raw(
        self,
        img: np.ndarray,
        *,
        lang: str = "eng",
        psm: int = 6,
        oem: int = 3,
        whitelist: Optional[str] = None,
        extra_config: Optional[List[str]] = None,
        tsv: bool = False,
        dpi: int = 300,
        timeout: int = 30,
    ) -> str:
        if not self.executable:
            raise RuntimeError("Tesseract is not installed or configured.")
        if img is None or img.size == 0:
            return ""

        png_bytes = self._encode_png(img)
        cmd = [self.executable]
        if self.tessdata_dir:
            cmd.extend(["--tessdata-dir", self.tessdata_dir])
        cmd.extend(["stdin", "stdout", "-l", lang, "--psm", str(psm), "--oem", str(oem)])
        cmd.extend(["--dpi", str(dpi)])
        if whitelist is not None:
            cmd.extend(["-c", f"tessedit_char_whitelist={whitelist}"])
        cmd.extend(["-c", "preserve_interword_spaces=1"])
        if extra_config:
            cmd.extend(extra_config)
        if tsv:
            cmd.append("tsv")

        try:
            proc = subprocess.run(
                cmd,
                input=png_bytes,
                capture_output=True,
                timeout=timeout,
                env=self._build_env(),
                creationflags=_creation_flags(),
            )
        except subprocess.TimeoutExpired:
            _log.warning("Tesseract OCR timed out (lang=%s, psm=%d)", lang, psm)
            return ""
        except OSError as exc:
            _log.error("Tesseract execution failed: %s", type(exc).__name__)
            return ""

        if proc.returncode != 0:
            _log.warning("Tesseract returned code %d (lang=%s)", proc.returncode, lang)
            return ""
        return proc.stdout.decode("utf-8", errors="replace")

    def ocr_text(
        self,
        img: np.ndarray,
        *,
        lang: str = "eng",
        psm: int = 6,
        whitelist: Optional[str] = None,
        dpi: int = 300,
        timeout: int = 30,
    ) -> str:
        raw = self._run_raw(
            img,
            lang=lang,
            psm=psm,
            whitelist=whitelist,
            tsv=False,
            dpi=dpi,
            timeout=timeout,
        )
        return raw.replace("\r\n", "\n").strip()

    def ocr_words(
        self,
        img: np.ndarray,
        *,
        lang: str = "eng",
        psm: int = 6,
        whitelist: Optional[str] = None,
        dpi: int = 300,
        timeout: int = 30,
    ) -> List[OcrWord]:
        tsv = self._run_raw(
            img,
            lang=lang,
            psm=psm,
            whitelist=whitelist,
            tsv=True,
            dpi=dpi,
            timeout=timeout,
        )
        if not tsv:
            return []
        words: List[OcrWord] = []
        reader = csv.DictReader(io.StringIO(tsv), delimiter="\t")
        for row in reader:
            try:
                level = int(row.get("level", "0"))
                if level != 5:
                    continue
                text = (row.get("text") or "").strip()
                if not text:
                    continue
                conf = float(row.get("conf", "-1"))
                words.append(
                    OcrWord(
                        text=text,
                        left=int(row.get("left", "0")),
                        top=int(row.get("top", "0")),
                        width=int(row.get("width", "0")),
                        height=int(row.get("height", "0")),
                        conf=conf,
                        line_num=int(row.get("line_num", "0")),
                        block_num=int(row.get("block_num", "0")),
                        par_num=int(row.get("par_num", "0")),
                    )
                )
            except (TypeError, ValueError):
                continue
        return words

    def ocr_text_and_conf(
        self,
        img: np.ndarray,
        *,
        lang: str = "eng",
        psm: int = 6,
        whitelist: Optional[str] = None,
        dpi: int = 300,
        timeout: int = 30,
    ) -> Tuple[str, Optional[float], List[OcrWord]]:
        words = self.ocr_words(
            img, lang=lang, psm=psm, whitelist=whitelist, dpi=dpi, timeout=timeout
        )
        if not words:
            return "", None, []
        lines: dict = {}
        confs: List[float] = []
        for w in words:
            key = (w.block_num, w.par_num, w.line_num)
            lines.setdefault(key, []).append(w)
            if w.conf >= 0:
                confs.append(w.conf)
        joined_lines: List[str] = []
        for key in sorted(lines.keys()):
            line_words = sorted(lines[key], key=lambda item: item.left)
            joined_lines.append(" ".join(w.text for w in line_words))
        avg_conf = (sum(confs) / len(confs)) if confs else None
        return "\n".join(joined_lines).strip(), avg_conf, words

    def detect_rotation_osd(self, img: np.ndarray) -> int:
        """Return clockwise rotation degrees needed (0, 90, 180, 270) via OSD."""
        if not self.executable or img is None or img.size == 0:
            return 0
        status = self.check_status()
        if not status.has_lang("osd"):
            return 0
        # Use a temp file since OSD outputs diagnostic text reliably
        fd, path = tempfile.mkstemp(prefix="fcs_osd_", suffix=".png")
        os.close(fd)
        try:
            cv2.imwrite(path, img)
            cmd = [self.executable]
            if self.tessdata_dir:
                cmd.extend(["--tessdata-dir", self.tessdata_dir])
            cmd.extend([path, "stdout", "--psm", "0", "-l", "osd"])
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=15,
                env=self._build_env(),
                creationflags=_creation_flags(),
            )
            combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
            m_rot = re.search(r"Rotate:\s*(\d+)", combined)
            m_conf = re.search(r"Orientation confidence:\s*([0-9.]+)", combined)
            if m_rot:
                deg = int(m_rot.group(1))
                conf = float(m_conf.group(1)) if m_conf else 0.0
                if deg in (90, 180, 270) and conf >= 3.0:
                    return deg
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        return 0
