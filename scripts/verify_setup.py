"""Offline setup verification script for Farmer Card Studio."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from farmer_card_studio.fonts import check_font_status
from farmer_card_studio.ocr.tesseract_runner import TesseractRunner


def main() -> int:
    ok = True
    print("=== Farmer Card Studio — Offline Setup Check ===")
    runner = TesseractRunner()
    st = runner.check_status(refresh=True)
    if not st.available:
        print(f"[FAIL] Tesseract OCR not found: {st.error}")
        print("       Install Tesseract-OCR locally with eng, ben, osd (and optional hin).")
        ok = False
    else:
        print(f"[OK]   Tesseract: {st.executable}")
        print(f"       Version:   {st.version}")
        print(f"       Tessdata:  {st.tessdata_dir}")
        for lang in ("eng", "ben"):
            if st.has_lang(lang):
                print(f"[OK]   Language pack: {lang}")
            else:
                print(f"[FAIL] Missing required language pack: {lang}.traineddata")
                ok = False
        if st.has_lang("hin"):
            print("[OK]   Optional language pack: hin")
        else:
            print("[INFO] Optional language pack 'hin' not installed.")
        if st.has_lang("osd"):
            print("[OK]   Orientation pack: osd")
        else:
            print("[WARN] Missing optional 'osd' pack (auto-rotation disabled).")

    print("\n=== Bundled Fonts ===")
    for fname, present in check_font_status().items():
        tag = "[OK]  " if present else "[FAIL]"
        print(f"{tag} {fname}")
        if not present:
            ok = False

    print("\n=== Python Runtime Packages ===")
    for mod in ("PySide6", "pypdfium2", "pdfplumber", "cv2", "PIL", "numpy", "qrcode"):
        try:
            __import__(mod)
            print(f"[OK]   {mod}")
        except ImportError:
            print(f"[FAIL] Missing Python package: {mod}")
            ok = False

    print("\nResult:", "READY" if ok else "INCOMPLETE")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
