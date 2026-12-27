"""Synthetic renderer, exact DPI, continuation sheet, QR round-trip, and export tests."""

from __future__ import annotations

import os
from pathlib import Path

import cv2
import numpy as np
import pypdfium2 as pdfium
import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from farmer_card_studio.models import CardSettings, FarmerRecord, LandRow
from farmer_card_studio.renderer.card_renderer import plan_back_pages, render_card_to_qimage
from farmer_card_studio.renderer.exporter import export_images, export_pdf

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _synthetic_record(num_rows: int = 1, long_bn_name: bool = False) -> FarmerRecord:
    rec = FarmerRecord()
    rec.set_manual("farmer_id", "91234567890")
    rec.set_manual("enrollment_number", "99_001_0001_000001_000001")
    rec.set_manual("farmer_name_en", "Arup Kumar Mondal")
    rec.set_manual(
        "farmer_name_local",
        "শ্রীযুক্ত অরূপ কুমার মণ্ডল ও দীর্ঘ পরীক্ষামূলক বাংলা নাম"
        if long_bn_name
        else "অরূপ কুমার মণ্ডল",
    )
    rec.set_manual("gender", "Male")
    rec.set_manual("dob", "15/04/1985")
    rec.set_manual("mobile", "9000001234")
    rec.set_manual("identifier_name_en", "Subodh Mondal")
    rec.set_manual("address_en", "DEMO VILLAGE, SAMPLE BLOCK, DIST 735202")
    for i in range(num_rows):
        row = LandRow()
        row.set_value("state", "WEST BENGAL")
        row.set_value("district", "JALPAIGURI")
        row.set_value("sub_district", "BANARHAT")
        row.set_value("village", f"Sample Village {i % 3} (D)")
        row.set_value("survey_no", str(200 + i))
        row.set_value("sub_survey_no", "*")
        row.set_value("owner_name", "অরূপ মণ্ডল")
        row.set_value("total_area_ha", "0.100000")
        row.set_value("assigned_area_ha", "0.050000")
        rec.land_rows.append(row)
    rec.set_manual("num_lands_owned", str(num_rows))
    rec.set_manual("total_land_area_ha", f"{num_rows * 0.05:.6f}")
    return rec


def test_exact_pixel_dimensions_300_and_600_dpi(qapp):
    s = CardSettings(width_mm=85.60, height_mm=53.98, export_dpi=300)
    assert s.pixel_size(300) == (1011, 638)
    assert s.pixel_size(600) == (2022, 1275)

    rec = _synthetic_record(num_rows=1)
    img = render_card_to_qimage(rec, s, "front", dpi=300)
    assert img.width() == 1011
    assert img.height() == 638


def test_continuation_sheets_for_0_1_and_15_rows(qapp):
    s = CardSettings(card_language="bn")
    assert len(plan_back_pages(_synthetic_record(0), s)) == 1
    assert len(plan_back_pages(_synthetic_record(1), s)) == 1
    plans_15 = plan_back_pages(_synthetic_record(15), s)
    assert len(plans_15) >= 2
    assert sum(len(p.rows) for p in plans_15) == 15
    assert plans_15[0].is_continuation is False
    assert plans_15[-1].is_continuation is True
    assert plans_15[-1].show_totals is True


def test_qr_roundtrip_encodes_only_farmer_id_when_confirmed(qapp, tmp_path: Path):
    rec = _synthetic_record(1)
    s = CardSettings(include_qr=True, card_language="en")

    # Without review confirmation, QR must NOT render
    img_unconfirmed = render_card_to_qimage(rec, s, "front", dpi=300, white_background=True)
    p_un = tmp_path / "unconfirmed.png"
    img_unconfirmed.save(str(p_un))
    det = cv2.QRCodeDetector()
    data_un, _, _ = det.detectAndDecode(cv2.imread(str(p_un)))
    assert data_un == ""

    # With review confirmation, QR MUST decode strictly to plain Farmer ID
    rec.review_confirmed = True
    img_conf = render_card_to_qimage(rec, s, "front", dpi=300, white_background=True)
    p_ok = tmp_path / "confirmed.png"
    img_conf.save(str(p_ok))
    data_ok, _, _ = det.detectAndDecode(cv2.imread(str(p_ok)))
    assert data_ok == "91234567890"


def test_export_all_formats_reopen_and_metadata(qapp, tmp_path: Path):
    rec = _synthetic_record(num_rows=15, long_bn_name=True)
    rec.review_confirmed = True
    s = CardSettings(export_dpi=300, card_language="bn", include_qr=True)

    # 1. Actual-size PDF
    pdf_actual = tmp_path / "card_actual.pdf"
    out_a = export_pdf(str(pdf_actual), rec, s, a4_side_by_side=False)
    assert out_a.success
    assert out_a.page_count >= 3  # front + back + continuation(s)
    doc = pdfium.PdfDocument(str(pdf_actual))
    try:
        w_pt, h_pt = doc[0].get_size()
        assert abs(w_pt * 25.4 / 72.0 - 85.60) < 0.8
        assert abs(h_pt * 25.4 / 72.0 - 53.98) < 0.8
    finally:
        doc.close()

    # 2. A4 side-by-side PDF with crop marks
    pdf_a4 = tmp_path / "card_a4.pdf"
    out_b = export_pdf(str(pdf_a4), rec, s, a4_side_by_side=True, crop_marks=True)
    assert out_b.success
    doc2 = pdfium.PdfDocument(str(pdf_a4))
    try:
        w_pt, h_pt = doc2[0].get_size()
        assert abs(w_pt * 25.4 / 72.0 - 210.0) < 1.0
        assert abs(h_pt * 25.4 / 72.0 - 297.0) < 1.0
    finally:
        doc2.close()

    # 3. PNG paired + continuation with DPI metadata
    out_png = export_images(str(tmp_path / "out_card.png"), rec, s, fmt="png")
    assert out_png.success
    assert len(out_png.files) >= 3
    with Image.open(out_png.files[0]) as im:
        assert im.size == (1011, 638)
        dpi = im.info.get("dpi")
        assert dpi and round(dpi[0]) == 300

    # 4. White-background JPEG paired + continuation
    out_jpg = export_images(str(tmp_path / "out_card.jpg"), rec, s, fmt="jpeg")
    assert out_jpg.success
    with Image.open(out_jpg.files[0]) as im:
        assert im.mode == "RGB"
        assert im.size == (1011, 638)
        dpi = im.info.get("dpi")
        assert dpi and round(dpi[0]) == 300
