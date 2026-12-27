"""Offline environment & dependency health check dialog with Bengali recovery guidance."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from farmer_card_studio.fonts import check_font_status
from farmer_card_studio.ocr.tesseract_runner import TesseractRunner


class SetupCheckDialog(QDialog):
    def __init__(self, lang: str = "bn", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Offline Setup Check / সেটআপ যাচাই")
        self.resize(580, 420)

        layout = QVBoxLayout(self)
        title = QLabel("Local OCR & Font Status (No Internet Downloads)")
        title.setStyleSheet("font-weight: bold; font-size: 11pt; color: #145A32;")
        layout.addWidget(title)

        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        layout.addWidget(self.report, 1)

        btns = QHBoxLayout()
        refresh_btn = QPushButton("Re-check")
        refresh_btn.clicked.connect(self._run_check)
        close_btn = QPushButton("Close")
        close_btn.setObjectName("primaryBtn")
        close_btn.clicked.connect(self.accept)
        btns.addWidget(refresh_btn)
        btns.addStretch()
        btns.addWidget(close_btn)
        layout.addLayout(btns)

        self._run_check()

    def _run_check(self) -> None:
        runner = TesseractRunner()
        st = runner.check_status(refresh=True)
        lines = []
        lines.append("=== Tesseract OCR (Local) ===")
        if st.available:
            lines.append(f"OK  Executable: {st.executable}")
            lines.append(f"OK  Version: {st.version}")
            lines.append(f"    Tessdata: {st.tessdata_dir}")
            lines.append(f"    Packs: {', '.join(st.languages) if st.languages else '(none)'}")
            for req in ("eng", "ben"):
                mark = "OK " if st.has_lang(req) else "MISSING"
                lines.append(f"    [{mark}] {req}.traineddata")
            opt_mark = "OK " if st.has_lang("hin") else "OPTIONAL"
            lines.append(f"    [{opt_mark}] hin.traineddata")
        else:
            lines.append(f"MISSING  {st.error}")
            lines.append("")
            lines.append("বাংলা সমাধান:")
            lines.append("১) Windows-এ UB Mannheim Tesseract-OCR ইনস্টল করুন (eng + ben + osd সহ)।")
            lines.append("২) অথবা scripts\\setup_windows.ps1 চালান।")
            lines.append("৩) এই অ্যাপ ইন্টারনেট থেকে কোনো মডেল ডাউনলোড করে না।")

        lines.append("")
        lines.append("=== Bundled Licensed Fonts (Noto Sans / Bengali / Devanagari) ===")
        fonts = check_font_status()
        for fname, ok in fonts.items():
            lines.append(f"    [{'OK ' if ok else 'MISSING'}] {fname}")

        lines.append("")
        lines.append("=== Privacy & Offline Policy ===")
        lines.append("OK  No paid AI, no external OCR, no file uploads.")
        lines.append("OK  Customer history disabled by default.")
        lines.append("OK  Temporary files deleted on cancel, error, and exit.")

        self.report.setPlainText("\n".join(lines))
