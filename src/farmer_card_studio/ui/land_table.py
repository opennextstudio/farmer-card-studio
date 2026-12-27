"""Editable 12-column (14-cell split ha/acre) land table + full-width expanded dialog."""

from __future__ import annotations

from typing import List, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from farmer_card_studio.i18n import tr
from farmer_card_studio.models import FieldStatus, LAND_CELL_KEYS, LandRow

LAND_COLUMNS: Tuple[Tuple[str, str], ...] = (
    ("state", "State/UT"),
    ("district", "District"),
    ("sub_district", "Sub District"),
    ("village", "Village"),
    ("survey_no", "S No."),
    ("sub_survey_no", "S/S no."),
    ("owner_name", "Owner Name"),
    ("identifier_name_type", "Identifier & Type"),
    ("owner_type", "Owner Type"),
    ("owner_share_type", "Share Type"),
    ("total_area_ha", "Total (ha)"),
    ("total_area_acre", "Total (acre)"),
    ("assigned_area_ha", "Assigned (ha)"),
    ("assigned_area_acre", "Assigned (acre)"),
)

_STATUS_BG = {
    FieldStatus.UNCERTAIN: QColor("#FEF3C7"),
    FieldStatus.CONFLICT: QColor("#FEE2E2"),
    FieldStatus.MANUAL: QColor("#EFF6FF"),
}


class LandTableEditor(QWidget):
    """Inline 14-cell table widget preserving all 12 source columns in source order."""

    table_changed = Signal()
    before_destructive_edit = Signal()  # lets MainWindow snapshot Undo stack
    cell_source_requested = Signal(int, str)  # row_idx, cell_key

    def __init__(self, lang: str = "bn", *, expanded_button: bool = True, parent=None) -> None:
        super().__init__(parent)
        self._lang = lang
        self._rows: List[LandRow] = []
        self._loading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.add_btn = QPushButton(tr("tbl_add", lang))
        self.add_btn.setObjectName("primaryBtn")
        self.add_btn.clicked.connect(self.add_row)
        self.del_btn = QPushButton(tr("tbl_delete", lang))
        self.del_btn.setObjectName("dangerBtn")
        self.del_btn.clicked.connect(self.delete_selected_row)
        self.up_btn = QPushButton(tr("tbl_up", lang))
        self.up_btn.clicked.connect(lambda: self.move_selected(-1))
        self.down_btn = QPushButton(tr("tbl_down", lang))
        self.down_btn.clicked.connect(lambda: self.move_selected(1))
        bar.addWidget(self.add_btn)
        bar.addWidget(self.del_btn)
        bar.addWidget(self.up_btn)
        bar.addWidget(self.down_btn)
        bar.addStretch()

        self.expand_btn = QPushButton(tr("tbl_expand", lang))
        self.expand_btn.setVisible(expanded_button)
        bar.addWidget(self.expand_btn)
        layout.addLayout(bar)

        self.table = QTableWidget(0, len(LAND_COLUMNS))
        self.table.setHorizontalHeaderLabels([lbl for _, lbl in LAND_COLUMNS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.setMinimumHeight(155)
        for c, (key, _) in enumerate(LAND_COLUMNS):
            w = 115 if key in ("village", "owner_name", "identifier_name_type") else 92
            if key in ("survey_no", "sub_survey_no"):
                w = 60
            self.table.setColumnWidth(c, w)

        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellDoubleClicked.connect(self._on_double_click)
        layout.addWidget(self.table)

        self.summary_lbl = QLabel("")
        self.summary_lbl.setWordWrap(True)
        self.summary_lbl.setStyleSheet("font-size: 8.8pt; font-weight: 600; color: #145A32;")
        layout.addWidget(self.summary_lbl)

    def set_language(self, lang: str) -> None:
        self._lang = lang
        self.add_btn.setText(tr("tbl_add", lang))
        self.del_btn.setText(tr("tbl_delete", lang))
        self.up_btn.setText(tr("tbl_up", lang))
        self.down_btn.setText(tr("tbl_down", lang))
        self.expand_btn.setText(tr("tbl_expand", lang))

    def bind_rows(self, rows: List[LandRow]) -> None:
        self._rows = rows
        self._refresh_table()

    def set_summary_text(self, text: str, *, is_error: bool = False) -> None:
        color = "#B42318" if is_error else "#145A32"
        self.summary_lbl.setStyleSheet(f"font-size: 8.8pt; font-weight: 600; color: {color};")
        self.summary_lbl.setText(text)

    def _refresh_table(self) -> None:
        self._loading = True
        try:
            self.table.setRowCount(len(self._rows))
            for r_idx, row in enumerate(self._rows):
                for c_idx, (key, _) in enumerate(LAND_COLUMNS):
                    fv = row.cells.get(key)
                    val = fv.value if fv else ""
                    item = QTableWidgetItem(val)
                    if fv and fv.status in _STATUS_BG:
                        item.setBackground(_STATUS_BG[fv.status])
                    if fv and fv.provenance.confidence is not None:
                        item.setToolTip(
                            f"{fv.provenance.method.value} • conf {fv.provenance.confidence:.0f}%"
                        )
                    self.table.setItem(r_idx, c_idx, item)
        finally:
            self._loading = False

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        r, c = item.row(), item.column()
        if 0 <= r < len(self._rows) and 0 <= c < len(LAND_COLUMNS):
            key = LAND_COLUMNS[c][0]
            self.before_destructive_edit.emit()
            self._rows[r].set_value(key, item.text(), manual=True)
            item.setBackground(_STATUS_BG[FieldStatus.MANUAL])
            self.table_changed.emit()

    def _on_double_click(self, row: int, col: int) -> None:
        if 0 <= row < len(self._rows) and 0 <= col < len(LAND_COLUMNS):
            self.cell_source_requested.emit(row, LAND_COLUMNS[col][0])

    def add_row(self) -> None:
        self.before_destructive_edit.emit()
        self._rows.append(LandRow())
        self._refresh_table()
        self.table.selectRow(len(self._rows) - 1)
        self.table_changed.emit()

    def delete_selected_row(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._rows):
            self.before_destructive_edit.emit()
            self._rows.pop(row)
            self._refresh_table()
            self.table_changed.emit()

    def move_selected(self, delta: int) -> None:
        row = self.table.currentRow()
        target = row + delta
        if 0 <= row < len(self._rows) and 0 <= target < len(self._rows):
            self.before_destructive_edit.emit()
            self._rows[row], self._rows[target] = self._rows[target], self._rows[row]
            self._refresh_table()
            self.table.selectRow(target)
            self.table_changed.emit()


class ExpandedLandTableDialog(QDialog):
    """Full-width modal editor for narrow screens (1366x768 friendly)."""

    def __init__(self, rows: List[LandRow], lang: str = "bn", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("sec_land", lang))
        self.resize(1220, 560)
        layout = QVBoxLayout(self)
        self.editor = LandTableEditor(lang=lang, expanded_button=False, parent=self)
        self.editor.bind_rows(rows)
        layout.addWidget(self.editor)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        close_btn = QPushButton("OK")
        close_btn.setObjectName("primaryBtn")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)
