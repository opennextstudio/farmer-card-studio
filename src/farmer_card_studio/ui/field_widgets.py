"""Tracked field widgets showing Extracted/Missing/Check/Manual/Conflict badges and click-to-source."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from farmer_card_studio.i18n import tr
from farmer_card_studio.models import FieldStatus, FieldValue


def _status_badge_key(status: FieldStatus) -> str:
    return {
        FieldStatus.EXTRACTED: "badge_extracted",
        FieldStatus.MISSING: "badge_missing",
        FieldStatus.UNCERTAIN: "badge_uncertain",
        FieldStatus.MANUAL: "badge_manual",
        FieldStatus.CONFLICT: "badge_conflict",
    }.get(status, "badge_missing")


class TrackedFieldWidget(QWidget):
    """Label + status badge + editable QLineEdit + click-to-source action."""

    value_changed = Signal(str, str)  # field_key, new_value
    source_requested = Signal(str)  # field_key

    def __init__(
        self,
        field_key: str,
        label_key: str,
        lang: str = "bn",
        *,
        placeholder: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.field_key = field_key
        self.label_key = label_key
        self._lang = lang
        self._updating = False
        self._status = FieldStatus.MISSING

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)

        self.label = QLabel(tr(label_key, lang))
        self.label.setStyleSheet("font-size: 8.8pt; font-weight: 600; color: #1F3B2B;")
        top.addWidget(self.label)
        top.addStretch()

        self.badge = QLabel(tr("badge_missing", lang))
        self.badge.setObjectName("statusBadge")
        self.badge.setProperty("status", "missing")
        self.badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.badge.mousePressEvent = lambda _e: self.source_requested.emit(self.field_key)
        top.addWidget(self.badge)

        self.src_btn = QPushButton("⌖")
        self.src_btn.setFixedSize(22, 20)
        self.src_btn.setToolTip("View source crop on original page")
        self.src_btn.setStyleSheet("padding: 0px; font-size: 9pt; border-radius: 4px;")
        self.src_btn.clicked.connect(lambda: self.source_requested.emit(self.field_key))
        top.addWidget(self.src_btn)

        outer.addLayout(top)

        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setProperty("fieldStatus", "missing")
        self.edit.textEdited.connect(self._on_edited)
        outer.addWidget(self.edit)

    def _on_edited(self, text: str) -> None:
        if self._updating:
            return
        self.set_status(FieldStatus.MANUAL if text.strip() else FieldStatus.MISSING)
        self.value_changed.emit(self.field_key, text)

    def set_field_value(self, fv: FieldValue) -> None:
        self._updating = True
        try:
            self.edit.setText(fv.value)
            self.set_status(fv.status)
            tip_parts = []
            if fv.provenance.page is not None:
                tip_parts.append(f"Page {fv.provenance.page + 1}")
            if fv.provenance.method:
                tip_parts.append(fv.provenance.method.value)
            if fv.provenance.confidence is not None:
                tip_parts.append(f"conf {fv.provenance.confidence:.0f}%")
            if fv.provenance.note:
                tip_parts.append(fv.provenance.note)
            if fv.provenance.raw_text and fv.provenance.raw_text != fv.value:
                tip_parts.append(f"raw: {fv.provenance.raw_text}")
            tip = " • ".join(tip_parts)
            self.badge.setToolTip(tip)
            self.edit.setToolTip(tip)
            self.src_btn.setEnabled(fv.provenance.page is not None)
        finally:
            self._updating = False

    def set_status(self, status: FieldStatus) -> None:
        self._status = status
        st_str = status.value
        self.badge.setProperty("status", st_str)
        self.badge.setText(tr(_status_badge_key(status), self._lang))
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)

        self.edit.setProperty("fieldStatus", st_str)
        self.edit.style().unpolish(self.edit)
        self.edit.style().polish(self.edit)

    def set_language(self, lang: str) -> None:
        self._lang = lang
        self.label.setText(tr(self.label_key, lang))
        self.badge.setText(tr(_status_badge_key(self._status), lang))

    def text(self) -> str:
        return self.edit.text()

    def clear(self) -> None:
        self._updating = True
        try:
            self.edit.clear()
            self.set_status(FieldStatus.MISSING)
            self.src_btn.setEnabled(False)
        finally:
            self._updating = False


class RelationshipComboWidget(QWidget):
    """Neutral-default relationship dropdown (never auto-inferred from gender)."""

    value_changed = Signal(str, str)

    _OPTIONS = [
        ("", "rel_unspecified"),
        ("S/O", "rel_so"),
        ("D/O", "rel_do"),
        ("W/O", "rel_wo"),
        ("C/O", "rel_co"),
    ]

    def __init__(self, lang: str = "bn", parent=None) -> None:
        super().__init__(parent)
        self._lang = lang
        self._updating = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        self.label = QLabel(tr("relationship", lang))
        self.label.setStyleSheet("font-size: 8.8pt; font-weight: 600; color: #1F3B2B;")
        layout.addWidget(self.label)

        self.combo = QComboBox()
        self._populate()
        self.combo.currentIndexChanged.connect(self._on_changed)
        layout.addWidget(self.combo)

    def _populate(self) -> None:
        cur = self.combo.currentData() or ""
        self._updating = True
        self.combo.clear()
        for val, key in self._OPTIONS:
            self.combo.addItem(tr(key, self._lang), val)
        idx = self.combo.findData(cur)
        self.combo.setCurrentIndex(max(0, idx))
        self._updating = False

    def _on_changed(self, _idx: int) -> None:
        if not self._updating:
            self.value_changed.emit("relationship", self.combo.currentData() or "")

    def set_value(self, value: str) -> None:
        self._updating = True
        idx = self.combo.findData((value or "").strip())
        self.combo.setCurrentIndex(max(0, idx))
        self._updating = False

    def set_language(self, lang: str) -> None:
        self._lang = lang
        self.label.setText(tr("relationship", lang))
        self._populate()
