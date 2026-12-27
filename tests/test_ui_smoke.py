"""Offscreen Qt UI smoke tests covering customer reset, undo, language toggle, and no-file entry."""

from __future__ import annotations

import os

import pytest
from PySide6.QtWidgets import QApplication

from farmer_card_studio.fonts import register_bundled_fonts
from farmer_card_studio.ui.main_window import MainWindow
from farmer_card_studio.ui.theme import STYLESHEET

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    register_bundled_fonts()
    app.setStyleSheet(STYLESHEET)
    return app


def test_mainwindow_constructs_and_toggles_language_and_undo(qapp):
    win = MainWindow()
    win.resize(1366, 768)
    win.show()
    qapp.processEvents()

    # Editable without any file loaded
    win._field_widgets["farmer_id"].edit.setText("99887766554")
    win._on_field_edited("farmer_id", "99887766554")
    assert win._record.get("farmer_id") == "99887766554"

    # Land row add + undo
    win.land_editor.add_row()
    assert len(win._record.land_rows) == 1
    win.undo()
    assert len(win._record.land_rows) == 0

    # Reset clears fields, photo, QR, and table together
    win._settings.include_qr = True
    win._record.review_confirmed = True
    win._reset_customer_state()
    assert win._record.get("farmer_id") == ""
    assert win._settings.include_qr is False
    assert win._record.review_confirmed is False
    assert not win._record.photo.is_present()
    assert len(win._record.land_rows) == 0

    # Toggle BN <-> EN cleanly
    win._toggle_ui_language()
    win._toggle_ui_language()
    win.close()
