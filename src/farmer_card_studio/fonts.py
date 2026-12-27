"""Bundled licensed font registration and resource path helpers."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List

from PySide6.QtGui import QFont, QFontDatabase

from farmer_card_studio.logging_utils import get_logger

_log = get_logger("fonts")

_REGISTERED = False
_FAMILIES: Dict[str, str] = {
    "latin": "Noto Sans",
    "bengali": "Noto Sans Bengali",
    "devanagari": "Noto Sans Devanagari",
}


def get_app_root() -> Path:
    """Return project root when running from source or bundle dir when frozen."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    # src/farmer_card_studio/fonts.py -> repo root
    return Path(__file__).resolve().parents[2]


def get_assets_dir() -> Path:
    return get_app_root() / "assets"


def get_fonts_dir() -> Path:
    return get_assets_dir() / "fonts"


def register_bundled_fonts() -> List[str]:
    """Load bundled Noto Sans, Bengali, and Devanagari TTF fonts into Qt."""
    global _REGISTERED
    if _REGISTERED:
        return list(_FAMILIES.values())

    fonts_dir = get_fonts_dir()
    loaded: List[str] = []
    expected = [
        "NotoSans-Regular.ttf",
        "NotoSans-Bold.ttf",
        "NotoSansBengali-Regular.ttf",
        "NotoSansBengali-Bold.ttf",
        "NotoSansDevanagari-Regular.ttf",
        "NotoSansDevanagari-Bold.ttf",
    ]
    for fname in expected:
        path = fonts_dir / fname
        if not path.exists():
            _log.warning("Bundled font missing: %s", fname)
            continue
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id >= 0:
            fams = QFontDatabase.applicationFontFamilies(font_id)
            loaded.extend(fams)
        else:
            _log.warning("Failed to load bundled font: %s", fname)

    available = set(QFontDatabase.families())
    if "Noto Sans" in available:
        _FAMILIES["latin"] = "Noto Sans"
    if "Noto Sans Bengali" in available:
        _FAMILIES["bengali"] = "Noto Sans Bengali"
    if "Noto Sans Devanagari" in available:
        _FAMILIES["devanagari"] = "Noto Sans Devanagari"

    _REGISTERED = True
    _log.info("Registered %d bundled font face(s)", len(loaded))
    return sorted(set(loaded))


def font_family_for_script(script: str = "latin") -> str:
    if script == "bengali" or script == "ben" or script == "bn":
        return _FAMILIES["bengali"]
    if script == "devanagari" or script == "hin" or script == "hi":
        return _FAMILIES["devanagari"]
    return _FAMILIES["latin"]


def contains_bengali(text: str) -> bool:
    return any("\u0980" <= ch <= "\u09FF" for ch in text)


def contains_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097F" for ch in text)


def make_shaped_font(
    point_size: float,
    *,
    bold: bool = False,
    script: str = "auto",
    text: str = "",
) -> QFont:
    """Create a QFont configured for Qt complex text shaping (HarfBuzz)."""
    if script == "auto":
        if contains_bengali(text):
            family = _FAMILIES["bengali"]
        elif contains_devanagari(text):
            family = _FAMILIES["devanagari"]
        else:
            family = _FAMILIES["latin"]
    else:
        family = font_family_for_script(script)

    font = QFont(family)
    font.setPointSizeF(point_size)
    font.setBold(bold)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


def ui_font_families() -> List[str]:
    """Return ordered fallback list so Latin + Bengali + Devanagari shape cleanly."""
    return [
        _FAMILIES["latin"],
        _FAMILIES["bengali"],
        _FAMILIES["devanagari"],
    ]


def check_font_status() -> Dict[str, bool]:
    fonts_dir = get_fonts_dir()
    return {
        "NotoSans-Regular.ttf": (fonts_dir / "NotoSans-Regular.ttf").exists(),
        "NotoSans-Bold.ttf": (fonts_dir / "NotoSans-Bold.ttf").exists(),
        "NotoSansBengali-Regular.ttf": (fonts_dir / "NotoSansBengali-Regular.ttf").exists(),
        "NotoSansBengali-Bold.ttf": (fonts_dir / "NotoSansBengali-Bold.ttf").exists(),
        "NotoSansDevanagari-Regular.ttf": (fonts_dir / "NotoSansDevanagari-Regular.ttf").exists(),
        "NotoSansDevanagari-Bold.ttf": (fonts_dir / "NotoSansDevanagari-Bold.ttf").exists(),
    }
