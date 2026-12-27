"""Live Front/Back/Continuation card preview panel with export & print controls."""

from __future__ import annotations

from typing import List

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from farmer_card_studio.i18n import tr
from farmer_card_studio.models import CardSettings, FarmerRecord
from farmer_card_studio.renderer.card_renderer import (
    BackPagePlan,
    plan_back_pages,
    render_back_card_page,
    render_front_card,
)
from farmer_card_studio.validation import validate_record


class _CardCanvasWidget(QWidget):
    """Paints Front and/or Back/Continuation sheets using the single physical-size renderer."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._record = FarmerRecord()
        self._settings = CardSettings()
        self._side_mode = "both"  # "front", "back", "both"
        self._zoom = 1.0
        self._plans: List[BackPagePlan] = []
        self.setMinimumSize(320, 220)

    def update_state(
        self,
        record: FarmerRecord,
        settings: CardSettings,
        side_mode: str,
        zoom: float,
    ) -> List[BackPagePlan]:
        self._record = record
        self._settings = settings
        self._side_mode = side_mode
        self._zoom = max(0.5, min(2.2, zoom))
        self._plans = plan_back_pages(record, settings)
        self._resize_for_content()
        self.update()
        return self._plans

    def _card_px_size(self) -> tuple[float, float]:
        # Reference preview scale: ~4.3 px per mm at zoom=1.0 (sharp & compact at 1366x768)
        base_px_per_mm = 4.35 * self._zoom
        return (
            self._settings.width_mm * base_px_per_mm,
            self._settings.height_mm * base_px_per_mm,
        )

    def _resize_for_content(self) -> None:
        cw, ch = self._card_px_size()
        count = 0
        if self._side_mode in ("front", "both"):
            count += 1
        if self._side_mode in ("back", "both"):
            count += max(1, len(self._plans))
        total_h = int(count * (ch + 24) + 28)
        total_w = int(cw + 36)
        self.setMinimumSize(max(360, total_w), max(240, total_h))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor("#EDF5F0"))

        cw, ch = self._card_px_size()
        x = max(16.0, (self.width() - cw) / 2.0)
        y = 14.0

        def _draw_label(txt: str, top_y: float) -> float:
            p.setPen(QColor("#145A32"))
            p.drawText(QRectF(x, top_y, cw, 16), int(Qt.AlignmentFlag.AlignCenter), txt)
            return top_y + 18.0

        def _draw_shadow(rect: QRectF) -> None:
            p.fillRect(rect.translated(3, 4), QColor(20, 90, 50, 32))

        if self._side_mode in ("front", "both"):
            y = _draw_label(tr("side_front", self._settings.card_language), y)
            frect = QRectF(x, y, cw, ch)
            _draw_shadow(frect)
            render_front_card(p, frect, self._record, self._settings)
            y += ch + 14.0

        if self._side_mode in ("back", "both"):
            for plan in self._plans:
                lbl = tr("side_back", self._settings.card_language)
                if plan.is_continuation:
                    lbl = f"{tr('card_continuation', self._settings.card_language)} ({plan.page_number}/{plan.total_back_pages})"
                elif plan.total_back_pages > 1:
                    lbl = f"{lbl} ({plan.page_number}/{plan.total_back_pages})"
                y = _draw_label(lbl, y)
                brect = QRectF(x, y, cw, ch)
                _draw_shadow(brect)
                render_back_card_page(p, brect, self._record, self._settings, plan)
                y += ch + 14.0

        p.end()


class PreviewPanel(QFrame):
    settings_changed = Signal()
    save_pdf_requested = Signal()
    save_image_requested = Signal()
    print_requested = Signal()
    review_confirmed_changed = Signal(bool)

    def __init__(self, settings: CardSettings, ui_lang: str = "bn", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("cardPanel")
        self._lang = ui_lang
        self._settings = settings
        self._record = FarmerRecord()
        self._side_mode = "both"

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # Header row
        hdr = QHBoxLayout()
        self.title_lbl = QLabel(tr("preview_title", ui_lang))
        self.title_lbl.setStyleSheet("font-size: 11.5pt; font-weight: bold; color: #145A32; border: none;")
        hdr.addWidget(self.title_lbl)
        hdr.addStretch()

        self.side_combo = QComboBox()
        self.side_combo.addItem(tr("side_both", ui_lang), "both")
        self.side_combo.addItem(tr("side_front", ui_lang), "front")
        self.side_combo.addItem(tr("side_back", ui_lang), "back")
        self.side_combo.currentIndexChanged.connect(self._on_side_changed)
        hdr.addWidget(self.side_combo)

        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(60, 180)
        self.zoom_slider.setValue(96)
        self.zoom_slider.setFixedWidth(95)
        self.zoom_slider.valueChanged.connect(lambda _v: self.refresh())
        hdr.addWidget(self.zoom_slider)
        root.addLayout(hdr)

        # Scrollable live preview canvas
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.canvas = _CardCanvasWidget()
        self.scroll.setWidget(self.canvas)
        root.addWidget(self.scroll, 1)

        # Continuation / page count info
        self.page_info_lbl = QLabel("")
        self.page_info_lbl.setStyleSheet("font-size: 8.2pt; color: #4A6355; border: none;")
        root.addWidget(self.page_info_lbl)

        # Card options box
        opts = QGridLayout()
        opts.setSpacing(6)

        self.card_lang_lbl = QLabel(tr("card_lang_label", ui_lang))
        self.card_lang_combo = QComboBox()
        self.card_lang_combo.addItem("বাংলা (BN)", "bn")
        self.card_lang_combo.addItem("English (EN)", "en")
        self.card_lang_combo.setCurrentIndex(0 if settings.card_language == "bn" else 1)
        self.card_lang_combo.currentIndexChanged.connect(self._on_opt_changed)
        opts.addWidget(self.card_lang_lbl, 0, 0)
        opts.addWidget(self.card_lang_combo, 0, 1)

        self.dpi_lbl = QLabel(tr("dpi_label", ui_lang))
        self.dpi_combo = QComboBox()
        self.dpi_combo.addItem("300 DPI", 300)
        self.dpi_combo.addItem("600 DPI", 600)
        self.dpi_combo.setCurrentIndex(0 if settings.export_dpi == 300 else 1)
        self.dpi_combo.currentIndexChanged.connect(self._on_opt_changed)
        opts.addWidget(self.dpi_lbl, 0, 2)
        opts.addWidget(self.dpi_combo, 0, 3)

        self.size_lbl = QLabel(tr("size_label", ui_lang))
        self.w_spin = QDoubleSpinBox()
        self.w_spin.setRange(50.0, 210.0)
        self.w_spin.setDecimals(2)
        self.w_spin.setValue(settings.width_mm)
        self.w_spin.valueChanged.connect(self._on_opt_changed)
        self.h_spin = QDoubleSpinBox()
        self.h_spin.setRange(40.0, 297.0)
        self.h_spin.setDecimals(2)
        self.h_spin.setValue(settings.height_mm)
        self.h_spin.valueChanged.connect(self._on_opt_changed)
        sz_row = QHBoxLayout()
        sz_row.addWidget(self.w_spin)
        sz_row.addWidget(QLabel("×"))
        sz_row.addWidget(self.h_spin)
        opts.addWidget(self.size_lbl, 1, 0)
        opts.addLayout(sz_row, 1, 1, 1, 3)

        self.mask_mob_cb = QCheckBox(tr("mask_mobile_cb", ui_lang))
        self.mask_mob_cb.setChecked(settings.mask_mobile)
        self.mask_mob_cb.toggled.connect(self._on_opt_changed)
        opts.addWidget(self.mask_mob_cb, 2, 0, 1, 2)

        self.show_aadhaar_cb = QCheckBox(tr("show_aadhaar_cb", ui_lang))
        self.show_aadhaar_cb.setChecked(False)
        self.show_aadhaar_cb.toggled.connect(self._on_opt_changed)
        opts.addWidget(self.show_aadhaar_cb, 2, 2, 1, 2)

        self.review_cb = QCheckBox(tr("review_confirmed_cb", ui_lang))
        self.review_cb.setStyleSheet("font-weight: 600; color: #145A32;")
        self.review_cb.toggled.connect(self._on_review_toggled)
        opts.addWidget(self.review_cb, 3, 0, 1, 4)

        self.qr_cb = QCheckBox(tr("include_qr_cb", ui_lang))
        self.qr_cb.setChecked(False)
        self.qr_cb.toggled.connect(self._on_qr_toggled)
        opts.addWidget(self.qr_cb, 4, 0, 1, 4)

        root.addLayout(opts)

        # Action buttons
        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.print_btn = QPushButton(tr("print_btn", ui_lang))
        self.print_btn.setObjectName("primaryBtn")
        self.print_btn.clicked.connect(self.print_requested.emit)
        self.save_pdf_btn = QPushButton(tr("save_pdf_btn", ui_lang))
        self.save_pdf_btn.clicked.connect(self.save_pdf_requested.emit)
        self.save_img_btn = QPushButton(tr("save_img_btn", ui_lang))
        self.save_img_btn.clicked.connect(self.save_image_requested.emit)
        actions.addWidget(self.print_btn, 1)
        actions.addWidget(self.save_pdf_btn, 1)
        actions.addWidget(self.save_img_btn, 1)
        root.addLayout(actions)

    def bind(self, record: FarmerRecord, settings: CardSettings) -> None:
        self._record = record
        self._settings = settings
        self.review_cb.blockSignals(True)
        self.review_cb.setChecked(record.review_confirmed)
        self.review_cb.blockSignals(False)
        self.qr_cb.blockSignals(True)
        self.qr_cb.setChecked(settings.include_qr and record.review_confirmed)
        self.qr_cb.blockSignals(False)
        self.show_aadhaar_cb.blockSignals(True)
        self.show_aadhaar_cb.setChecked(settings.show_aadhaar_last4)
        self.show_aadhaar_cb.blockSignals(False)
        self.refresh()

    def set_language(self, ui_lang: str) -> None:
        self._lang = ui_lang
        self.title_lbl.setText(tr("preview_title", ui_lang))
        cur_side = self.side_combo.currentData()
        self.side_combo.clear()
        self.side_combo.addItem(tr("side_both", ui_lang), "both")
        self.side_combo.addItem(tr("side_front", ui_lang), "front")
        self.side_combo.addItem(tr("side_back", ui_lang), "back")
        self.side_combo.setCurrentIndex(max(0, self.side_combo.findData(cur_side)))
        self.card_lang_lbl.setText(tr("card_lang_label", ui_lang))
        self.dpi_lbl.setText(tr("dpi_label", ui_lang))
        self.size_lbl.setText(tr("size_label", ui_lang))
        self.mask_mob_cb.setText(tr("mask_mobile_cb", ui_lang))
        self.show_aadhaar_cb.setText(tr("show_aadhaar_cb", ui_lang))
        self.review_cb.setText(tr("review_confirmed_cb", ui_lang))
        self.qr_cb.setText(tr("include_qr_cb", ui_lang))
        self.print_btn.setText(tr("print_btn", ui_lang))
        self.save_pdf_btn.setText(tr("save_pdf_btn", ui_lang))
        self.save_img_btn.setText(tr("save_img_btn", ui_lang))
        self.refresh()

    def _on_side_changed(self, _idx: int) -> None:
        self._side_mode = self.side_combo.currentData() or "both"
        self.refresh()

    def _on_opt_changed(self, *_args) -> None:
        self._settings.card_language = self.card_lang_combo.currentData() or "bn"
        self._settings.export_dpi = int(self.dpi_combo.currentData() or 300)
        self._settings.width_mm = float(self.w_spin.value())
        self._settings.height_mm = float(self.h_spin.value())
        self._settings.mask_mobile = self.mask_mob_cb.isChecked()
        self._settings.show_aadhaar_last4 = self.show_aadhaar_cb.isChecked()
        self.settings_changed.emit()
        self.refresh()

    def _on_review_toggled(self, checked: bool) -> None:
        self._record.review_confirmed = checked
        if not checked and self.qr_cb.isChecked():
            self.qr_cb.blockSignals(True)
            self.qr_cb.setChecked(False)
            self.qr_cb.blockSignals(False)
            self._settings.include_qr = False
        self.review_confirmed_changed.emit(checked)
        self.refresh()

    def _on_qr_toggled(self, checked: bool) -> None:
        if checked:
            val = validate_record(self._record)
            if not self._record.review_confirmed or not val.farmer_id_valid:
                QMessageBox.information(
                    self,
                    tr("qr_review_title", self._lang),
                    tr("qr_review_msg", self._lang),
                )
                self.qr_cb.blockSignals(True)
                self.qr_cb.setChecked(False)
                self.qr_cb.blockSignals(False)
                self._settings.include_qr = False
                return
        self._settings.include_qr = checked
        self.settings_changed.emit()
        self.refresh()

    def refresh(self) -> None:
        plans = self.canvas.update_state(
            self._record,
            self._settings,
            self._side_mode,
            self.zoom_slider.value() / 100.0,
        )
        px_w, px_h = self._settings.pixel_size()
        extra = ""
        if len(plans) > 1:
            extra = f" • ⚠ {len(plans)} back/continuation sheets"
        self.page_info_lbl.setText(
            f"{self._settings.width_mm:.2f} × {self._settings.height_mm:.2f} mm • "
            f"{px_w} × {px_h} px @ {self._settings.export_dpi} DPI{extra}"
        )
