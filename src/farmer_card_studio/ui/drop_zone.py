"""Browse / Drag & Drop PDF selector widget."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from farmer_card_studio.i18n import tr


class PdfDropZone(QFrame):
    file_selected = Signal(str)

    def __init__(self, lang: str = "bn", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self._lang = lang

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)

        self.title_lbl = QLabel(tr("browse_title", lang))
        self.title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_lbl.setStyleSheet("font-size: 10.5pt; font-weight: bold; color: #145A32; border: none; background: transparent;")
        layout.addWidget(self.title_lbl)

        self.hint_lbl = QLabel(tr("browse_hint", lang))
        self.hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_lbl.setWordWrap(True)
        self.hint_lbl.setStyleSheet("font-size: 8.5pt; color: #4A6355; border: none; background: transparent;")
        layout.addWidget(self.hint_lbl)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.browse_btn = QPushButton(tr("browse_btn", lang))
        self.browse_btn.setObjectName("primaryBtn")
        self.browse_btn.clicked.connect(self._open_file_dialog)
        btn_row.addWidget(self.browse_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

    def set_language(self, lang: str) -> None:
        self._lang = lang
        self.title_lbl.setText(tr("browse_title", lang))
        self.hint_lbl.setText(tr("browse_hint", lang))
        self.browse_btn.setText(tr("browse_btn", lang))

    def _open_file_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("browse_btn", self._lang),
            "",
            "PDF Files (*.pdf);;All Files (*.*)",
        )
        if path:
            self.file_selected.emit(path)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() == ".pdf":
                    event.acceptProposedAction()
                    self.setProperty("dragActive", True)
                    self.style().unpolish(self)
                    self.style().polish(self)
                    return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.setProperty("dragActive", False)
        self.style().unpolish(self)
        self.style().polish(self)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self.setProperty("dragActive", False)
        self.style().unpolish(self)
        self.style().polish(self)
        for url in event.mimeData().urls():
            if url.isLocalFile():
                p = url.toLocalFile()
                if Path(p).suffix.lower() == ".pdf":
                    self.file_selected.emit(p)
                    event.acceptProposedAction()
                    return
        event.ignore()
