"""Source page viewer with highlighted crop box, manual rectangle OCR, and annexure/unmatched tabs."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QRubberBand,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from farmer_card_studio.i18n import tr
from farmer_card_studio.models import BBox, FIELD_KEYS, FarmerRecord
from farmer_card_studio.ocr.region_ocr import ocr_region_generic
from farmer_card_studio.ocr.tesseract_runner import TesseractRunner


class _InteractivePageCanvas(QLabel):
    region_selected = Signal(object)  # BBox

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._base_pixmap: Optional[QPixmap] = None
        self._highlight: Optional[BBox] = None
        self._scale: float = 0.55
        self._origin: Optional[QPoint] = None
        self._rubber = QRubberBand(QRubberBand.Shape.Rectangle, self)

    def set_image(self, pixmap: Optional[QPixmap]) -> None:
        self._base_pixmap = pixmap
        self._render()

    def set_highlight(self, bbox: Optional[BBox]) -> None:
        self._highlight = bbox
        self._render()

    def set_scale(self, scale: float) -> None:
        self._scale = max(0.2, min(2.0, scale))
        self._render()

    def _render(self) -> None:
        if self._base_pixmap is None or self._base_pixmap.isNull():
            self.clear()
            return
        w = max(1, int(round(self._base_pixmap.width() * self._scale)))
        h = max(1, int(round(self._base_pixmap.height() * self._scale)))
        scaled = self._base_pixmap.scaled(
            w,
            h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        if self._highlight is not None:
            p = QPainter(scaled)
            x0, y0, x1, y1 = self._highlight.to_pixel_rect(scaled.width(), scaled.height())
            rect = QRect(x0, y0, max(2, x1 - x0), max(2, y1 - y0))
            p.fillRect(rect, QColor(255, 212, 59, 65))
            p.setPen(QPen(QColor("#B42318"), 3))
            p.drawRect(rect)
            p.end()
        self.setPixmap(scaled)
        self.resize(scaled.size())

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.pixmap() and not self.pixmap().isNull():
            self._origin = event.position().toPoint()
            self._rubber.setGeometry(QRect(self._origin, self._origin))
            self._rubber.show()

    def mouseMoveEvent(self, event) -> None:
        if self._origin is not None:
            self._rubber.setGeometry(QRect(self._origin, event.position().toPoint()).normalized())

    def mouseReleaseEvent(self, event) -> None:
        if self._origin is not None and event.button() == Qt.MouseButton.LeftButton:
            rect = QRect(self._origin, event.position().toPoint()).normalized()
            self._rubber.hide()
            self._origin = None
            pm = self.pixmap()
            if pm and not pm.isNull() and rect.width() >= 8 and rect.height() >= 8:
                bbox = BBox.from_pixel_rect(
                    rect.left(), rect.top(), rect.right(), rect.bottom(), pm.width(), pm.height()
                )
                self._highlight = bbox
                self._render()
                self.region_selected.emit(bbox)


class SourceViewerDialog(QDialog):
    """Displays original rendered pages with source highlight, manual OCR, unmatched & annexure text."""

    apply_ocr_to_field = Signal(str, str, int, object, object, str)
    # (field_key, text, page_idx, bbox, conf, method)

    def __init__(
        self,
        page_paths: List[str],
        record: FarmerRecord,
        lang: str = "bn",
        initial_page: int = 0,
        initial_bbox: Optional[BBox] = None,
        initial_field_key: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._lang = lang
        self._page_paths = list(page_paths)
        self._record = record
        self._current_page = max(0, min(initial_page, max(0, len(page_paths) - 1)))
        self._last_bbox: Optional[BBox] = initial_bbox
        self._last_conf: Optional[float] = None
        self._last_method: str = "region_ocr"
        self._runner = TesseractRunner()

        self.setWindowTitle(tr("source_viewer_btn", lang))
        self.resize(1040, 680)

        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs)

        # Tab 1: Original Page & Manual Rectangle OCR
        page_tab = QWidget()
        p_layout = QVBoxLayout(page_tab)

        top_bar = QHBoxLayout()
        top_bar.addWidget(QLabel("Page:"))
        self.page_combo = QComboBox()
        for i in range(len(self._page_paths)):
            self.page_combo.addItem(f"Page {i + 1}", i)
        self.page_combo.setCurrentIndex(self._current_page)
        self.page_combo.currentIndexChanged.connect(self._on_page_changed)
        top_bar.addWidget(self.page_combo)

        top_bar.addWidget(QLabel("OCR Lang:"))
        self.ocr_lang_combo = QComboBox()
        self.ocr_lang_combo.addItem("English (eng)", "eng")
        self.ocr_lang_combo.addItem("Bengali (ben)", "ben")
        self.ocr_lang_combo.addItem("Hindi (hin)", "hin")
        top_bar.addWidget(self.ocr_lang_combo)

        zoom_out = QPushButton("-")
        zoom_out.setFixedWidth(30)
        zoom_out.clicked.connect(lambda: self._adjust_zoom(-0.15))
        zoom_in = QPushButton("+")
        zoom_in.setFixedWidth(30)
        zoom_in.clicked.connect(lambda: self._adjust_zoom(0.15))
        top_bar.addWidget(zoom_out)
        top_bar.addWidget(zoom_in)
        top_bar.addStretch()
        p_layout.addLayout(top_bar)

        self.scroll = QScrollArea()
        self.canvas = _InteractivePageCanvas()
        self.canvas.region_selected.connect(self._on_region_selected)
        self.scroll.setWidget(self.canvas)
        p_layout.addWidget(self.scroll, 1)

        ocr_bar = QHBoxLayout()
        ocr_bar.addWidget(QLabel("Selected OCR:"))
        self.ocr_result_edit = QPlainTextEdit()
        self.ocr_result_edit.setFixedHeight(56)
        self.ocr_result_edit.setPlaceholderText("Drag a rectangle on the page above to run local OCR...")
        ocr_bar.addWidget(self.ocr_result_edit, 1)

        assign_col = QVBoxLayout()
        self.target_field_combo = QComboBox()
        for fk in FIELD_KEYS:
            self.target_field_combo.addItem(tr(fk, lang), fk)
        if initial_field_key:
            idx = self.target_field_combo.findData(initial_field_key)
            if idx >= 0:
                self.target_field_combo.setCurrentIndex(idx)
        assign_col.addWidget(self.target_field_combo)
        self.apply_btn = QPushButton("Apply to Field")
        self.apply_btn.setObjectName("primaryBtn")
        self.apply_btn.clicked.connect(self._apply_ocr)
        assign_col.addWidget(self.apply_btn)
        ocr_bar.addLayout(assign_col)
        p_layout.addLayout(ocr_bar)

        tabs.addTab(page_tab, "Source Pages")

        # Tab 2: Annexure text (kept strictly off card)
        annex_edit = QPlainTextEdit()
        annex_edit.setReadOnly(True)
        annex_edit.setPlainText(
            record.annexure_text
            or "No annexure text extracted. (Annexure stays off the printed card.)"
        )
        tabs.addTab(annex_edit, "Annexure (Page 2)")

        # Tab 3: Unmatched text viewer
        unm_edit = QPlainTextEdit()
        unm_edit.setReadOnly(True)
        unm_lines = [
            f"[Page {it.page + 1} • {it.section}]\n{it.text}"
            for it in record.unmatched_items
            if it.section == "unmatched"
        ]
        unm_edit.setPlainText("\n\n".join(unm_lines) or "No unmatched text blocks.")
        tabs.addTab(unm_edit, "Unmatched Text")

        close_row = QHBoxLayout()
        close_row.addStretch()
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        close_row.addWidget(close_btn)
        root.addLayout(close_row)

        self._load_current_page()
        if initial_bbox is not None:
            self.canvas.set_highlight(initial_bbox)

    def _load_current_page(self) -> None:
        if not self._page_paths or self._current_page >= len(self._page_paths):
            self.canvas.set_image(None)
            return
        p = Path(self._page_paths[self._current_page])
        if p.is_file():
            pm = QPixmap(str(p))
            self.canvas.set_image(pm)
        else:
            self.canvas.set_image(None)

    def _on_page_changed(self, idx: int) -> None:
        self._current_page = max(0, idx)
        self.canvas.set_highlight(None)
        self._load_current_page()

    def _adjust_zoom(self, delta: float) -> None:
        self.canvas.set_scale(self.canvas._scale + delta)

    def _on_region_selected(self, bbox: BBox) -> None:
        if not self._page_paths or self._current_page >= len(self._page_paths):
            return
        path = self._page_paths[self._current_page]
        img = cv2.imread(path)
        if img is None:
            return
        h, w = img.shape[:2]
        rect = bbox.to_pixel_rect(w, h)
        lang = self.ocr_lang_combo.currentData() or "eng"
        status = self._runner.check_status()
        if not status.available or not status.has_lang(lang):
            self.ocr_result_edit.setPlainText(
                f"Tesseract pack '{lang}' is unavailable. Check Setup."
            )
            return
        res = ocr_region_generic(self._runner, img, rect, lang=lang, psm=6)
        self._last_bbox = bbox
        self._last_conf = res.confidence
        self._last_method = res.method
        self.ocr_result_edit.setPlainText(res.normalized or res.raw_text)

    def _apply_ocr(self) -> None:
        text = self.ocr_result_edit.toPlainText().strip()
        fkey = self.target_field_combo.currentData()
        if fkey and text:
            self.apply_ocr_to_field.emit(
                fkey, text, self._current_page, self._last_bbox, self._last_conf, self._last_method
            )
            self.accept()
