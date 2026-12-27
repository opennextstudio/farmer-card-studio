"""Actual-size print dialog with printer selection, X/Y offsets, back rotation, and Epson L8050 test sheet."""

from __future__ import annotations

from PySide6.QtCore import QMarginsF, QRectF, QSizeF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter
from PySide6.QtPrintSupport import QPrintPreviewDialog, QPrinter, QPrinterInfo
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from farmer_card_studio.models import CardSettings, FarmerRecord
from farmer_card_studio.renderer.card_renderer import (
    draw_crop_marks,
    plan_back_pages,
    render_alignment_test_sheet,
    render_back_card_page,
    render_front_card,
)


class PrintCardDialog(QDialog):
    """Operator print dialog preserving exact millimeter dimensions (no fit-to-page)."""

    def __init__(
        self,
        record: FarmerRecord,
        settings: CardSettings,
        lang: str = "bn",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._record = record
        self._settings = settings
        self._lang = lang

        self.setWindowTitle("Print Card — Actual Size (100%)")
        self.resize(470, 390)

        root = QVBoxLayout(self)
        form = QFormLayout()

        self.printer_combo = QComboBox()
        printers = QPrinterInfo.availablePrinterNames()
        if printers:
            for name in printers:
                self.printer_combo.addItem(name)
            # Highlight Epson L8050 if installed
            for i, name in enumerate(printers):
                if "l8050" in name.lower():
                    self.printer_combo.setCurrentIndex(i)
                    break
        else:
            self.printer_combo.addItem("(No printer detected)")
        form.addRow("Printer:", self.printer_combo)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("A4 Side-by-Side (Front + Back)", "a4_pair")
        self.mode_combo.addItem("Separate Actual-Size Pages (Front, Back, ...)", "actual_pages")
        self.mode_combo.addItem("Front Only", "front_only")
        self.mode_combo.addItem("Back / Continuation Only", "back_only")
        form.addRow("Layout:", self.mode_combo)

        self.front_x = self._mm_spin(settings.front_offset_x_mm)
        self.front_y = self._mm_spin(settings.front_offset_y_mm)
        f_row = QHBoxLayout()
        f_row.addWidget(QLabel("X:"))
        f_row.addWidget(self.front_x)
        f_row.addWidget(QLabel("Y:"))
        f_row.addWidget(self.front_y)
        form.addRow("Front Offset (mm):", f_row)

        self.back_x = self._mm_spin(settings.back_offset_x_mm)
        self.back_y = self._mm_spin(settings.back_offset_y_mm)
        b_row = QHBoxLayout()
        b_row.addWidget(QLabel("X:"))
        b_row.addWidget(self.back_x)
        b_row.addWidget(QLabel("Y:"))
        b_row.addWidget(self.back_y)
        form.addRow("Back Offset (mm):", b_row)

        self.rotate_back_cb = QCheckBox("Rotate Back 180° (for duplex/manual flip)")
        self.rotate_back_cb.setChecked(settings.rotate_back_180)
        form.addRow("", self.rotate_back_cb)

        self.crop_marks_cb = QCheckBox("Include Crop Marks")
        self.crop_marks_cb.setChecked(settings.include_crop_marks)
        form.addRow("", self.crop_marks_cb)

        root.addLayout(form)

        plans = plan_back_pages(record, settings)
        if len(plans) > 1:
            warn = QLabel(
                f"⚠ {len(plans)} back/continuation pages will print so no land rows are truncated."
            )
            warn.setWordWrap(True)
            warn.setStyleSheet("color: #9A3412; font-weight: bold;")
            root.addWidget(warn)

        note = QLabel(
            "Note: Disable 'Fit to Page' in your printer driver (e.g. Epson L8050) "
            "and verify with the Test Alignment Sheet first. Physical tray alignment "
            "must always be measured on actual paper/PVC tray."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #4A6355; font-size: 8.5pt;")
        root.addWidget(note)

        btns = QHBoxLayout()
        self.align_btn = QPushButton("Test Alignment Sheet")
        self.align_btn.clicked.connect(self._preview_alignment)
        self.preview_btn = QPushButton("Print Preview...")
        self.preview_btn.setObjectName("primaryBtn")
        self.preview_btn.clicked.connect(self._preview_cards)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        btns.addWidget(self.align_btn)
        btns.addStretch()
        btns.addWidget(self.preview_btn)
        btns.addWidget(close_btn)
        root.addLayout(btns)

    def _mm_spin(self, val: float) -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setRange(-25.0, 25.0)
        s.setSingleStep(0.5)
        s.setDecimals(1)
        s.setValue(val)
        return s

    def _sync_settings(self) -> None:
        self._settings.front_offset_x_mm = self.front_x.value()
        self._settings.front_offset_y_mm = self.front_y.value()
        self._settings.back_offset_x_mm = self.back_x.value()
        self._settings.back_offset_y_mm = self.back_y.value()
        self._settings.rotate_back_180 = self.rotate_back_cb.isChecked()
        self._settings.include_crop_marks = self.crop_marks_cb.isChecked()

    def _make_printer(self, *, force_a4: bool = False) -> QPrinter:
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        pname = self.printer_combo.currentText()
        if pname and not pname.startswith("("):
            printer.setPrinterName(pname)
        mode = self.mode_combo.currentData()
        if force_a4 or mode == "a4_pair":
            page_size = QPageSize(QPageSize.PageSizeId.A4)
            layout = QPageLayout(
                page_size, QPageLayout.Orientation.Portrait, QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter
            )
        else:
            page_size = QPageSize(
                QSizeF(self._settings.height_mm, self._settings.width_mm),
                QPageSize.Unit.Millimeter,
            )
            layout = QPageLayout(
                page_size, QPageLayout.Orientation.Landscape, QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter
            )
        printer.setPageLayout(layout)
        printer.setFullPage(True)
        return printer

    def _preview_alignment(self) -> None:
        self._sync_settings()
        try:
            printer = self._make_printer(force_a4=True)
            dlg = QPrintPreviewDialog(printer, self)
            dlg.setWindowTitle("Epson L8050 / Actual-Size Alignment Test Sheet")
            dlg.paintRequested.connect(self._paint_alignment)
            dlg.exec()
        except Exception as exc:
            QMessageBox.warning(self, "Printer Error", f"Could not open print preview: {type(exc).__name__}")

    def _paint_alignment(self, printer: QPrinter) -> None:
        painter = QPainter(printer)
        if not painter.isActive():
            return
        try:
            px_per_mm = printer.resolution() / 25.4
            pt_mm = 72.0 / 25.4
            scale = px_per_mm / pt_mm
            painter.scale(scale, scale)
            page_rect_pt = QRectF(0, 0, 210.0 * pt_mm, 297.0 * pt_mm)
            render_alignment_test_sheet(painter, page_rect_pt, self._settings)
        finally:
            painter.end()

    def _preview_cards(self) -> None:
        self._sync_settings()
        plans = plan_back_pages(self._record, self._settings)
        if len(plans) > 1 and self.mode_combo.currentData() != "front_only":
            reply = QMessageBox.question(
                self,
                "Multiple Pages",
                f"This card requires {len(plans)} back/continuation sheets to avoid cutting off land rows.\nContinue to print preview?",
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        try:
            printer = self._make_printer(force_a4=False)
            dlg = QPrintPreviewDialog(printer, self)
            dlg.setWindowTitle("Actual-Size Print Preview")
            dlg.paintRequested.connect(self._paint_cards)
            dlg.exec()
        except Exception as exc:
            QMessageBox.warning(self, "Printer Error", f"Could not open print preview: {type(exc).__name__}")

    def _paint_cards(self, printer: QPrinter) -> None:
        painter = QPainter(printer)
        if not painter.isActive():
            return
        try:
            px_per_mm = printer.resolution() / 25.4
            cw = self._settings.width_mm * px_per_mm
            ch = self._settings.height_mm * px_per_mm
            mode = self.mode_combo.currentData()
            plans = plan_back_pages(self._record, self._settings)
            crops = self._settings.include_crop_marks

            def _draw_back_with_opts(rect: QRectF, plan) -> None:
                if self._settings.rotate_back_180:
                    painter.save()
                    c = rect.center()
                    painter.translate(c)
                    painter.rotate(180)
                    painter.translate(-c)
                    render_back_card_page(painter, rect, self._record, self._settings, plan)
                    painter.restore()
                else:
                    render_back_card_page(painter, rect, self._record, self._settings, plan)
                if crops:
                    _crop_dpi(painter, rect, px_per_mm)

            def _crop_dpi(pt: QPainter, r: QRectF, ppm: float) -> None:
                pt_mm = 72.0 / 25.4
                sc = ppm / pt_mm
                pt.save()
                pt.scale(sc, sc)
                draw_crop_marks(pt, QRectF(r.left() / sc, r.top() / sc, r.width() / sc, r.height() / sc))
                pt.restore()

            if mode == "a4_pair":
                a4_w = 210.0 * px_per_mm
                gap = 8.0 * px_per_mm
                sx = (a4_w - (cw * 2 + gap)) / 2.0
                sy = 20.0 * px_per_mm
                fr = QRectF(
                    sx + self._settings.front_offset_x_mm * px_per_mm,
                    sy + self._settings.front_offset_y_mm * px_per_mm,
                    cw,
                    ch,
                )
                br = QRectF(
                    sx + cw + gap + self._settings.back_offset_x_mm * px_per_mm,
                    sy + self._settings.back_offset_y_mm * px_per_mm,
                    cw,
                    ch,
                )
                render_front_card(painter, fr, self._record, self._settings)
                if crops:
                    _crop_dpi(painter, fr, px_per_mm)
                _draw_back_with_opts(br, plans[0])
                for p in plans[1:]:
                    printer.newPage()
                    _draw_back_with_opts(
                        QRectF(sx + self._settings.back_offset_x_mm * px_per_mm, sy + self._settings.back_offset_y_mm * px_per_mm, cw, ch),
                        p,
                    )
            else:
                first = True
                if mode in ("actual_pages", "front_only"):
                    fr = QRectF(
                        self._settings.front_offset_x_mm * px_per_mm,
                        self._settings.front_offset_y_mm * px_per_mm,
                        cw,
                        ch,
                    )
                    render_front_card(painter, fr, self._record, self._settings)
                    if crops:
                        _crop_dpi(painter, fr, px_per_mm)
                    first = False
                if mode in ("actual_pages", "back_only"):
                    for p in plans:
                        if not first:
                            printer.newPage()
                        br = QRectF(
                            self._settings.back_offset_x_mm * px_per_mm,
                            self._settings.back_offset_y_mm * px_per_mm,
                            cw,
                            ch,
                        )
                        _draw_back_with_opts(br, p)
                        first = False
        finally:
            painter.end()
