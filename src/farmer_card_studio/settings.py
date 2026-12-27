"""Non-PII application preferences. Customer history is disabled by default."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from farmer_card_studio.logging_utils import get_logger
from farmer_card_studio.models import CardSettings

_log = get_logger("settings")


@dataclass
class AppPreferences:
    ui_language: str = "bn"  # "bn" or "en"
    card_language: str = "bn"  # "bn" or "en"
    ocr_local_language: str = "ben"  # "ben" default; "hin" optional
    card_width_mm: float = 85.60
    card_height_mm: float = 53.98
    export_dpi: int = 300
    jpeg_quality: int = 95
    mask_mobile: bool = False
    include_crop_marks: bool = False
    front_offset_x_mm: float = 0.0
    front_offset_y_mm: float = 0.0
    back_offset_x_mm: float = 0.0
    back_offset_y_mm: float = 0.0
    rotate_back_180: bool = False
    preferred_printer: str = ""
    history_enabled: bool = False  # explicitly disabled by default for privacy

    def to_card_settings(self) -> CardSettings:
        return CardSettings(
            width_mm=self.card_width_mm,
            height_mm=self.card_height_mm,
            export_dpi=self.export_dpi,
            card_language=self.card_language,
            mask_mobile=self.mask_mobile,
            include_qr=False,  # Always starts OFF for each customer
            show_aadhaar_last4=False,  # Always hidden by default
            include_crop_marks=self.include_crop_marks,
            jpeg_quality=self.jpeg_quality,
            front_offset_x_mm=self.front_offset_x_mm,
            front_offset_y_mm=self.front_offset_y_mm,
            back_offset_x_mm=self.back_offset_x_mm,
            back_offset_y_mm=self.back_offset_y_mm,
            rotate_back_180=self.rotate_back_180,
        )


def _config_path() -> Path:
    import os

    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "OpenNextStudio" / "FarmerCardStudio" / "prefs.json"


def load_preferences() -> AppPreferences:
    path = _config_path()
    if not path.exists():
        return AppPreferences()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        prefs = AppPreferences()
        for k in asdict(prefs).keys():
            if k in raw:
                setattr(prefs, k, raw[k])
        # Guard invariants
        prefs.history_enabled = False
        if prefs.export_dpi not in (300, 600):
            prefs.export_dpi = 300
        if prefs.ui_language not in ("bn", "en"):
            prefs.ui_language = "bn"
        if prefs.card_language not in ("bn", "en"):
            prefs.card_language = "bn"
        if prefs.ocr_local_language not in ("ben", "hin"):
            prefs.ocr_local_language = "ben"
        return prefs
    except (OSError, ValueError, TypeError):
        _log.warning("Could not read preferences file; using defaults")
        return AppPreferences()


def save_preferences(prefs: AppPreferences) -> None:
    path = _config_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(prefs)
        data["history_enabled"] = False
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        _log.warning("Could not save preferences file")
