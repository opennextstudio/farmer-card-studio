"""Main resizable two-column window for Farmer Card Studio (1366x768 friendly)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QThread
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from farmer_card_studio import __app_name__, __version__
from farmer_card_studio.i18n import tr
from farmer_card_studio.logging_utils import get_logger
from farmer_card_studio.models import (
    BBox,
    CardSettings,
    ExtractionMethod,
    ExtractionResult,
    FarmerRecord,
    FieldStatus,
)
from farmer_card_studio.renderer.exporter import default_neutral_stem, export_images, export_pdf
from farmer_card_studio.settings import AppPreferences, load_preferences, save_preferences
from farmer_card_studio.temp_manager import TempSessionManager
from farmer_card_studio.ui.drop_zone import PdfDropZone
from farmer_card_studio.ui.field_widgets import RelationshipComboWidget, TrackedFieldWidget
from farmer_card_studio.ui.land_table import ExpandedLandTableDialog, LandTableEditor
from farmer_card_studio.ui.photo_editor import PhotoEditorWidget
from farmer_card_studio.ui.preview_panel import PreviewPanel
from farmer_card_studio.ui.print_dialog import PrintCardDialog
from farmer_card_studio.ui.setup_dialog import SetupCheckDialog
from farmer_card_studio.ui.source_viewer import SourceViewerDialog
from farmer_card_studio.ui.worker import ExtractionWorker
from farmer_card_studio.validation import validate_record

_log = get_logger("ui.main")


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._prefs: AppPreferences = load_preferences()
        self._lang: str = self._prefs.ui_language
        self._settings: CardSettings = self._prefs.to_card_settings()
        self._record: FarmerRecord = FarmerRecord(local_language=self._prefs.ocr_local_language)
        self._undo_stack: List[FarmerRecord] = []
        self._temp_mgr = TempSessionManager()
        self._current_pdf_path: Optional[str] = None
        self._rendered_pages: List[str] = []
        self._generation: int = 0
        self._worker_thread: Optional[QThread] = None
        self._worker: Optional[ExtractionWorker] = None
        self._field_widgets: Dict[str, TrackedFieldWidget] = {}

        self.setWindowTitle(f"{__app_name__} v{__version__} — OpenNext Studio")
        self.resize(1340, 740)
        self.setMinimumSize(960, 620)

        self._build_ui()
        self._bind_record_to_ui()

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("rootWidget")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Top header bar
        hdr = QFrame()
        hdr.setObjectName("headerBar")
        h_lay = QHBoxLayout(hdr)
        h_lay.setContentsMargins(14, 8, 14, 8)
        h_lay.setSpacing(10)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.app_title_lbl = QLabel(tr("app_title", self._lang))
        self.app_title_lbl.setObjectName("appTitle")
        self.app_sub_lbl = QLabel(tr("app_subtitle", self._lang))
        self.app_sub_lbl.setObjectName("appSubtitle")
        title_col.addWidget(self.app_title_lbl)
        title_col.addWidget(self.app_sub_lbl)
        h_lay.addLayout(title_col)

        self.offline_badge = QLabel(tr("offline_badge", self._lang))
        self.offline_badge.setObjectName("offlineBadge")
        h_lay.addWidget(self.offline_badge)
        h_lay.addStretch()

        self.ocr_lang_lbl = QLabel(tr("local_ocr_lang", self._lang) + ":")
        self.ocr_lang_lbl.setStyleSheet("font-size: 8.5pt; color: #365242;")
        h_lay.addWidget(self.ocr_lang_lbl)
        self.ocr_lang_combo = QComboBox()
        self.ocr_lang_combo.addItem("বাংলা (ben)", "ben")
        self.ocr_lang_combo.addItem("हिन्दी (hin)", "hin")
        self.ocr_lang_combo.setCurrentIndex(0 if self._prefs.ocr_local_language == "ben" else 1)
        self.ocr_lang_combo.currentIndexChanged.connect(self._on_ocr_lang_changed)
        h_lay.addWidget(self.ocr_lang_combo)

        self.source_btn = QPushButton(tr("source_viewer_btn", self._lang))
        self.source_btn.clicked.connect(lambda: self._open_source_viewer())
        h_lay.addWidget(self.source_btn)

        self.setup_btn = QPushButton(tr("setup_check_btn", self._lang))
        self.setup_btn.clicked.connect(self._open_setup_dialog)
        h_lay.addWidget(self.setup_btn)

        self.lang_btn = QPushButton(tr("lang_toggle", self._lang))
        self.lang_btn.clicked.connect(self._toggle_ui_language)
        h_lay.addWidget(self.lang_btn)

        outer.addWidget(hdr)

        # Personal-use disclaimer ribbon
        self.disclaimer_lbl = QLabel(tr("disclaimer_card", self._lang))
        self.disclaimer_lbl.setObjectName("disclaimerBanner")
        self.disclaimer_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self.disclaimer_lbl)

        # Main resizable two-column splitter
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        outer.addWidget(splitter, 1)

        # LEFT COLUMN: Drop zone + progress + editable form immediately BELOW
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_content = QWidget()
        left_lay = QVBoxLayout(left_content)
        left_lay.setContentsMargins(12, 10, 8, 12)
        left_lay.setSpacing(10)

        self.drop_zone = PdfDropZone(lang=self._lang)
        self.drop_zone.file_selected.connect(self.open_pdf_file)
        left_lay.addWidget(self.drop_zone)

        # Progress + action toolbar directly under drop zone
        prog_row = QHBoxLayout()
        prog_row.setSpacing(6)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        prog_row.addWidget(self.progress_bar, 1)

        self.cancel_btn = QPushButton(tr("cancel_btn", self._lang))
        self.cancel_btn.setObjectName("dangerBtn")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self.cancel_extraction)
        prog_row.addWidget(self.cancel_btn)

        self.reextract_btn = QPushButton(tr("reextract_btn", self._lang))
        self.reextract_btn.setEnabled(False)
        self.reextract_btn.clicked.connect(self.reextract_current)
        prog_row.addWidget(self.reextract_btn)

        self.undo_btn = QPushButton(tr("undo_btn", self._lang))
        self.undo_btn.setEnabled(False)
        self.undo_btn.clicked.connect(self.undo)
        prog_row.addWidget(self.undo_btn)

        self.clear_btn = QPushButton(tr("clear_btn", self._lang))
        self.clear_btn.setObjectName("dangerBtn")
        self.clear_btn.clicked.connect(self.clear_form_confirmed)
        prog_row.addWidget(self.clear_btn)
        left_lay.addLayout(prog_row)

        self.status_lbl = QLabel(tr("status_ready", self._lang))
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setStyleSheet("font-size: 8.8pt; color: #1E5631;")
        left_lay.addWidget(self.status_lbl)

        self.issues_lbl = QLabel("")
        self.issues_lbl.setWordWrap(True)
        self.issues_lbl.setVisible(False)
        self.issues_lbl.setStyleSheet(
            "background-color: #FEF3C7; border: 1px solid #FCD34D; border-radius: 6px; "
            "padding: 6px 10px; color: #92400E; font-size: 8.6pt;"
        )
        left_lay.addWidget(self.issues_lbl)

        # Group 1: Enrollment & Farmer ID
        self.grp_ids = QGroupBox(tr("sec_ids", self._lang))
        g_ids = QGridLayout(self.grp_ids)
        g_ids.addWidget(self._make_field("enrollment_number"), 0, 0)
        g_ids.addWidget(self._make_field("farmer_id"), 0, 1)
        left_lay.addWidget(self.grp_ids)

        # Group 2: Photo
        self.grp_photo = QGroupBox(tr("sec_photo", self._lang))
        g_photo = QVBoxLayout(self.grp_photo)
        self.photo_editor = PhotoEditorWidget(lang=self._lang)
        self.photo_editor.photo_changed.connect(self._on_photo_changed)
        g_photo.addWidget(self.photo_editor)
        left_lay.addWidget(self.grp_photo)

        # Group 3: Farmer Details
        self.grp_details = QGroupBox(tr("sec_details", self._lang))
        g_det = QGridLayout(self.grp_details)
        g_det.addWidget(self._make_field("farmer_name_en"), 0, 0)
        g_det.addWidget(self._make_field("farmer_name_local"), 0, 1)
        g_det.addWidget(self._make_field("gender"), 1, 0)
        g_det.addWidget(self._make_field("caste_category"), 1, 1)
        g_det.addWidget(self._make_field("dob", placeholder="DD/MM/YYYY"), 2, 0)
        g_det.addWidget(self._make_field("printed_age"), 2, 1)
        g_det.addWidget(self._make_field("identifier_name_en"), 3, 0)
        g_det.addWidget(self._make_field("identifier_name_local"), 3, 1)
        self.rel_widget = RelationshipComboWidget(lang=self._lang)
        self.rel_widget.value_changed.connect(self._on_field_edited)
        g_det.addWidget(self.rel_widget, 4, 0, 1, 2)
        left_lay.addWidget(self.grp_details)

        # Group 4: Contact & Residence
        self.grp_contact = QGroupBox(tr("sec_contact", self._lang))
        g_con = QGridLayout(self.grp_contact)
        g_con.addWidget(self._make_field("mobile"), 0, 0)
        g_con.addWidget(self._make_field("email"), 0, 1)
        g_con.addWidget(self._make_field("address_en"), 1, 0, 1, 2)
        g_con.addWidget(self._make_field("address_local"), 2, 0, 1, 2)
        g_con.addWidget(self._make_field("farmer_type"), 3, 0)
        g_con.addWidget(self._make_field("occupations"), 3, 1)
        g_con.addWidget(self._make_field("aadhaar_last4", placeholder="Last 4 digits only"), 4, 0, 1, 2)
        left_lay.addWidget(self.grp_contact)

        # Group 5: Land Table (12 source columns split into 14 cells)
        self.grp_land = QGroupBox(tr("sec_land", self._lang))
        g_land = QVBoxLayout(self.grp_land)
        self.land_editor = LandTableEditor(lang=self._lang, expanded_button=True)
        self.land_editor.before_destructive_edit.connect(self._push_undo)
        self.land_editor.table_changed.connect(self._on_land_changed)
        self.land_editor.expand_btn.clicked.connect(self._open_expanded_table)
        self.land_editor.cell_source_requested.connect(self._on_cell_source_requested)
        g_land.addWidget(self.land_editor)
        left_lay.addWidget(self.grp_land)

        # Group 6: Printed Totals & Page 2 Cross-Check
        self.grp_totals = QGroupBox(tr("sec_totals", self._lang))
        g_tot = QGridLayout(self.grp_totals)
        g_tot.addWidget(self._make_field("total_land_area_ha"), 0, 0)
        g_tot.addWidget(self._make_field("num_lands_owned"), 0, 1)
        g_tot.addWidget(self._make_field("annexure_date"), 1, 0)
        g_tot.addWidget(self._make_field("annexure_farmer_name"), 1, 1)
        left_lay.addWidget(self.grp_totals)

        left_lay.addStretch()
        left_scroll.setWidget(left_content)
        splitter.addWidget(left_scroll)

        # RIGHT COLUMN: Sticky live preview panel
        right_wrap = QWidget()
        rw_lay = QVBoxLayout(right_wrap)
        rw_lay.setContentsMargins(6, 10, 12, 12)
        self.preview_panel = PreviewPanel(self._settings, ui_lang=self._lang)
        self.preview_panel.settings_changed.connect(self._on_settings_changed)
        self.preview_panel.review_confirmed_changed.connect(lambda _c: self._refresh_validation())
        self.preview_panel.save_pdf_requested.connect(self._save_pdf)
        self.preview_panel.save_image_requested.connect(self._save_images)
        self.preview_panel.print_requested.connect(self._open_print_dialog)
        rw_lay.addWidget(self.preview_panel)
        splitter.addWidget(right_wrap)

        splitter.setSizes([760, 560])

    def _make_field(self, key: str, *, placeholder: str = "") -> TrackedFieldWidget:
        w = TrackedFieldWidget(key, key, lang=self._lang, placeholder=placeholder)
        w.value_changed.connect(self._on_field_edited)
        w.source_requested.connect(self._open_source_for_field)
        self._field_widgets[key] = w
        return w

    def _push_undo(self) -> None:
        self._undo_stack.append(self._record.clone())
        if len(self._undo_stack) > 30:
            self._undo_stack.pop(0)
        self.undo_btn.setEnabled(True)

    def undo(self) -> None:
        if not self._undo_stack:
            return
        self._record = self._undo_stack.pop()
        self.undo_btn.setEnabled(bool(self._undo_stack))
        self._bind_record_to_ui()

    def _confirm_discard_if_dirty(self) -> bool:
        if not self._record.dirty:
            return True
        ans = QMessageBox.question(
            self,
            tr("discard_title", self._lang),
            tr("discard_msg", self._lang),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return ans == QMessageBox.StandardButton.Yes

    def _reset_customer_state(self) -> None:
        """Reset previous customer's photo, fields, QR, table, and temp images together."""
        self._record.reset()
        self._settings.include_qr = False
        self._settings.show_aadhaar_last4 = False
        self._undo_stack.clear()
        self.undo_btn.setEnabled(False)
        self._rendered_pages = []
        self._temp_mgr.clear_subdir("pages")
        self._bind_record_to_ui()

    def clear_form_confirmed(self) -> None:
        if not self._confirm_discard_if_dirty():
            return
        self.cancel_extraction()
        self._current_pdf_path = None
        self.reextract_btn.setEnabled(False)
        self._reset_customer_state()
        self.status_lbl.setText(tr("status_ready", self._lang))

    def open_pdf_file(self, pdf_path: str) -> None:
        if not self._confirm_discard_if_dirty():
            return
        self.cancel_extraction()
        self._reset_customer_state()
        self._current_pdf_path = pdf_path
        self.reextract_btn.setEnabled(True)
        self._start_worker(pdf_path)

    def reextract_current(self) -> None:
        if not self._current_pdf_path:
            return
        self.cancel_extraction()
        self._push_undo()
        self._start_worker(self._current_pdf_path, preserve_manual=True)

    def _start_worker(self, pdf_path: str, *, preserve_manual: bool = False) -> None:
        self._generation += 1
        gen = self._generation
        self._preserve_manual_snapshot = self._record.clone() if preserve_manual else None

        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(5)
        self.cancel_btn.setVisible(True)
        self.status_lbl.setText(tr("status_processing", self._lang, cur=1, total="?"))

        thread = QThread(self)
        local_lang = self.ocr_lang_combo.currentData() or "ben"
        worker = ExtractionWorker(gen, pdf_path, local_lang, self._temp_mgr)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._on_worker_progress)
        worker.finished.connect(self._on_worker_finished)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)

        self._worker = worker
        self._worker_thread = thread
        thread.start()

    def cancel_extraction(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
        self._generation += 1  # invalidate any in-flight signal immediately
        self.progress_bar.setVisible(False)
        self.cancel_btn.setVisible(False)
        self._worker = None
        self._worker_thread = None

    def _on_worker_progress(self, gen: int, cur: int, total: int, msg: str) -> None:
        if gen != self._generation:
            return
        pct = int(round(cur / max(1, total) * 90))
        self.progress_bar.setValue(pct)
        self.status_lbl.setText(msg)

    def _on_worker_finished(self, gen: int, result: ExtractionResult) -> None:
        if gen != self._generation:
            # Stale worker result from a previously opened file — drop safely!
            return
        self.progress_bar.setVisible(False)
        self.cancel_btn.setVisible(False)
        self._worker = None
        self._worker_thread = None

        if result.cancelled:
            self.status_lbl.setText(tr("status_cancelled", self._lang))
            return
        if result.error_message:
            self.status_lbl.setText(result.error_message.replace("\n", " • "))
            QMessageBox.warning(self, "PDF Error", result.error_message)
            return

        new_rec = result.record
        # On Re-extract, preserve operator manual edits without silently overwriting them
        prev = getattr(self, "_preserve_manual_snapshot", None)
        if prev is not None:
            for k, old_fv in prev.fields.items():
                if old_fv.provenance.manually_edited:
                    new_rec.fields[k] = old_fv.clone()
            if prev.photo.source == "upload" and prev.photo.is_present():
                new_rec.photo = prev.photo.clone()
            new_rec.dirty = prev.dirty
            self._preserve_manual_snapshot = None

        self._record = new_rec
        self._rendered_pages = list(result.rendered_page_paths)
        self._settings.include_qr = False  # Always reset QR off until operator confirms
        self._record.review_confirmed = False
        self._bind_record_to_ui()

        status_msg = tr("status_done", self._lang, sec=result.elapsed_sec)
        if result.warnings:
            status_msg += "  ⚠ " + " | ".join(result.warnings)
        self.status_lbl.setText(status_msg)

    def _bind_record_to_ui(self) -> None:
        for k, widget in self._field_widgets.items():
            widget.set_field_value(self._record.field(k))
        self.rel_widget.set_value(self._record.get("relationship"))
        self.photo_editor.bind_photo(self._record.photo)
        self.land_editor.bind_rows(self._record.land_rows)
        self.preview_panel.bind(self._record, self._settings)
        self._refresh_validation()

    def _on_field_edited(self, key: str, value: str) -> None:
        self._record.set_manual(key, value)
        # Changing key IDs invalidates prior review confirmation
        if key in ("farmer_id", "farmer_name_en", "farmer_name_local", "total_land_area_ha", "num_lands_owned"):
            self._record.review_confirmed = False
            self._settings.include_qr = False
            self.preview_panel.bind(self._record, self._settings)
        self.preview_panel.refresh()
        self._refresh_validation()

    def _on_photo_changed(self) -> None:
        self._record.dirty = True
        self.preview_panel.refresh()

    def _on_land_changed(self) -> None:
        self._record.dirty = True
        self._record.review_confirmed = False
        self._settings.include_qr = False
        self.preview_panel.bind(self._record, self._settings)
        self._refresh_validation()

    def _on_settings_changed(self) -> None:
        self._prefs.card_language = self._settings.card_language
        self._prefs.export_dpi = self._settings.export_dpi
        self._prefs.card_width_mm = self._settings.width_mm
        self._prefs.card_height_mm = self._settings.height_mm
        self._prefs.mask_mobile = self._settings.mask_mobile
        self._prefs.front_offset_x_mm = self._settings.front_offset_x_mm
        self._prefs.front_offset_y_mm = self._settings.front_offset_y_mm
        self._prefs.back_offset_x_mm = self._settings.back_offset_x_mm
        self._prefs.back_offset_y_mm = self._settings.back_offset_y_mm
        self._prefs.rotate_back_180 = self._settings.rotate_back_180
        save_preferences(self._prefs)

    def _on_ocr_lang_changed(self) -> None:
        lang = self.ocr_lang_combo.currentData() or "ben"
        self._prefs.ocr_local_language = lang
        save_preferences(self._prefs)

    def _refresh_validation(self) -> None:
        val = validate_record(self._record)
        # Flag conflicting annexure name directly on widgets
        has_name_conflict = any(i.code == "NAME_CONFLICT" for i in val.issues)
        if has_name_conflict and "annexure_farmer_name" in self._field_widgets:
            self._field_widgets["annexure_farmer_name"].set_status(FieldStatus.CONFLICT)

        if self._lang == "bn":
            sum_txt = (
                f"সারি: {val.row_count} "
                f"(মুদ্রিত: {val.printed_count if val.printed_count is not None else '—'}) • "
                f"বরাদ্দ যোগফল: {val.assigned_sum_ha} হে. "
                f"(মুদ্রিত মোট: {val.printed_total_ha or '—'})"
            )
            issue_lines = [f"• {i.message_bn}" for i in val.issues]
        else:
            sum_txt = (
                f"Rows: {val.row_count} "
                f"(Printed: {val.printed_count if val.printed_count is not None else '—'}) • "
                f"Assigned Sum: {val.assigned_sum_ha} ha "
                f"(Printed Total: {val.printed_total_ha or '—'})"
            )
            issue_lines = [f"• {i.message_en}" for i in val.issues]

        mismatch = (val.total_matches is False) or (val.count_matches is False)
        self.land_editor.set_summary_text(sum_txt, is_error=mismatch)

        if issue_lines:
            self.issues_lbl.setVisible(True)
            self.issues_lbl.setText("\n".join(issue_lines))
        else:
            self.issues_lbl.setVisible(False)

    def _open_expanded_table(self) -> None:
        dlg = ExpandedLandTableDialog(self._record.land_rows, lang=self._lang, parent=self)
        dlg.editor.before_destructive_edit.connect(self._push_undo)
        dlg.editor.table_changed.connect(self._on_land_changed)
        dlg.exec()
        self.land_editor.bind_rows(self._record.land_rows)
        self._refresh_validation()
        self.preview_panel.refresh()

    def _open_source_for_field(self, field_key: str) -> None:
        fv = self._record.field(field_key)
        page_idx = fv.provenance.page if fv.provenance.page is not None else 0
        self._open_source_viewer(page_idx=page_idx, bbox=fv.provenance.bbox, field_key=field_key)

    def _on_cell_source_requested(self, row_idx: int, cell_key: str) -> None:
        if 0 <= row_idx < len(self._record.land_rows):
            fv = self._record.land_rows[row_idx].cells.get(cell_key)
            if fv and fv.provenance.page is not None:
                self._open_source_viewer(page_idx=fv.provenance.page, bbox=fv.provenance.bbox)

    def _open_source_viewer(
        self,
        page_idx: int = 0,
        bbox: Optional[BBox] = None,
        field_key: str = "",
    ) -> None:
        if not self._rendered_pages and not self._record.annexure_text:
            QMessageBox.information(
                self,
                tr("source_viewer_btn", self._lang),
                "Open a receipt PDF first to inspect source pages and annexure.",
            )
            return
        dlg = SourceViewerDialog(
            self._rendered_pages,
            self._record,
            lang=self._lang,
            initial_page=page_idx,
            initial_bbox=bbox,
            initial_field_key=field_key,
            parent=self,
        )
        dlg.apply_ocr_to_field.connect(self._apply_region_ocr)
        dlg.exec()

    def _apply_region_ocr(
        self,
        field_key: str,
        text: str,
        page_idx: int,
        bbox: Optional[BBox],
        conf: Optional[float],
        method_str: str,
    ) -> None:
        self._push_undo()
        method = ExtractionMethod.REGION_OCR
        if method_str == "ocr_eng":
            method = ExtractionMethod.OCR_ENG
        elif method_str == "ocr_ben":
            method = ExtractionMethod.OCR_BEN
        elif method_str == "ocr_hin":
            method = ExtractionMethod.OCR_HIN
        self._record.field(field_key).set_extracted(
            text, text, page=page_idx, bbox=bbox, method=method, confidence=conf
        )
        self._record.dirty = True
        self._bind_record_to_ui()

    def _open_setup_dialog(self) -> None:
        SetupCheckDialog(lang=self._lang, parent=self).exec()

    def _confirm_overwrite(self, path: str) -> bool:
        p = Path(path)
        if not p.exists():
            return True
        ans = QMessageBox.question(
            self,
            tr("overwrite_title", self._lang),
            tr("overwrite_msg", self._lang, path=str(p)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return ans == QMessageBox.StandardButton.Yes

    def _save_pdf(self) -> None:
        choice = QMessageBox(self)
        choice.setWindowTitle("Save PDF Layout")
        choice.setText("Choose PDF page layout:")
        btn_a4 = choice.addButton("A4 Side-by-Side (with optional crop marks)", QMessageBox.ButtonRole.AcceptRole)
        btn_cr80 = choice.addButton("Separate Actual-Size Pages", QMessageBox.ButtonRole.AcceptRole)
        choice.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        choice.exec()
        clicked = choice.clickedButton()
        if clicked not in (btn_a4, btn_cr80):
            return
        a4 = clicked == btn_a4
        default_name = f"{default_neutral_stem()}_{'a4_pair' if a4 else 'actual'}.pdf"
        path, _ = QFileDialog.getSaveFileName(self, "Save PDF", default_name, "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        if not self._confirm_overwrite(path):
            return
        outcome = export_pdf(
            path,
            self._record,
            self._settings,
            a4_side_by_side=a4,
            crop_marks=a4,
        )
        if outcome.success:
            QMessageBox.information(
                self, "Saved", f"Saved and verified ({outcome.page_count} page(s)):\n{path}"
            )
        else:
            QMessageBox.warning(self, "Save Failed", outcome.error)

    def _save_images(self) -> None:
        default_name = f"{default_neutral_stem()}.png"
        path, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Save Front & Back Images",
            default_name,
            "PNG Images (*.png);;JPEG Images (*.jpg *.jpeg)",
        )
        if not path:
            return
        fmt = "jpeg" if ("jpg" in selected_filter.lower() or path.lower().endswith((".jpg", ".jpeg"))) else "png"
        outcome = export_images(path, self._record, self._settings, fmt=fmt)
        if outcome.success:
            files_txt = "\n".join(outcome.files)
            QMessageBox.information(
                self,
                "Saved",
                f"Saved and verified {len(outcome.files)} file(s) at {self._settings.export_dpi} DPI:\n{files_txt}",
            )
        else:
            QMessageBox.warning(self, "Save Failed", outcome.error)

    def _open_print_dialog(self) -> None:
        PrintCardDialog(self._record, self._settings, lang=self._lang, parent=self).exec()
        self._on_settings_changed()

    def _toggle_ui_language(self) -> None:
        self._lang = "en" if self._lang == "bn" else "bn"
        self._prefs.ui_language = self._lang
        save_preferences(self._prefs)
        self._retranslate()

    def _retranslate(self) -> None:
        self.app_title_lbl.setText(tr("app_title", self._lang))
        self.app_sub_lbl.setText(tr("app_subtitle", self._lang))
        self.offline_badge.setText(tr("offline_badge", self._lang))
        self.disclaimer_lbl.setText(tr("disclaimer_card", self._lang))
        self.ocr_lang_lbl.setText(tr("local_ocr_lang", self._lang) + ":")
        self.source_btn.setText(tr("source_viewer_btn", self._lang))
        self.setup_btn.setText(tr("setup_check_btn", self._lang))
        self.lang_btn.setText(tr("lang_toggle", self._lang))
        self.drop_zone.set_language(self._lang)
        self.cancel_btn.setText(tr("cancel_btn", self._lang))
        self.reextract_btn.setText(tr("reextract_btn", self._lang))
        self.undo_btn.setText(tr("undo_btn", self._lang))
        self.clear_btn.setText(tr("clear_btn", self._lang))
        self.grp_ids.setTitle(tr("sec_ids", self._lang))
        self.grp_photo.setTitle(tr("sec_photo", self._lang))
        self.grp_details.setTitle(tr("sec_details", self._lang))
        self.grp_contact.setTitle(tr("sec_contact", self._lang))
        self.grp_land.setTitle(tr("sec_land", self._lang))
        self.grp_totals.setTitle(tr("sec_totals", self._lang))
        for w in self._field_widgets.values():
            w.set_language(self._lang)
        self.rel_widget.set_language(self._lang)
        self.photo_editor.set_language(self._lang)
        self.land_editor.set_language(self._lang)
        self.preview_panel.set_language(self._lang)
        self._refresh_validation()

    def closeEvent(self, event) -> None:
        if not self._confirm_discard_if_dirty():
            event.ignore()
            return
        self.cancel_extraction()
        self._temp_mgr.cleanup()
        super().closeEvent(event)
