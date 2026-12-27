"""Application entry point configuring Qt fonts, palette, theme, and high-DPI."""

from __future__ import annotations

import sys

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from farmer_card_studio import __app_name__, __org_name__
from farmer_card_studio.fonts import register_bundled_fonts, ui_font_families
from farmer_card_studio.logging_utils import configure_logging
from farmer_card_studio.ui.main_window import MainWindow
from farmer_card_studio.ui.theme import STYLESHEET


def create_app(argv: list[str] | None = None) -> QApplication:
    configure_logging()
    app = QApplication.instance()
    if app is None:
        app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(__app_name__)
    app.setOrganizationName(__org_name__)
    register_bundled_fonts()
    font = QFont()
    font.setFamilies(ui_font_families())
    font.setPointSize(10)
    app.setFont(font)
    app.setStyleSheet(STYLESHEET)
    return app


def main() -> int:
    app = create_app(sys.argv)
    win = MainWindow()
    win.show()
    return app.exec()
