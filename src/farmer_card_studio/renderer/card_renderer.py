"""Single physical-size QPainter renderer for Front, Back, Continuation Sheets, and Alignment Sheet.

All coordinates are authored in millimeters and scaled uniformly onto the target
device rectangle (preview widget, QImage, QPdfWriter, or QPrinter).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QTransform,
)

from farmer_card_studio.fonts import (
    contains_bengali,
    contains_devanagari,
    make_shaped_font,
    register_bundled_fonts,
)
from farmer_card_studio.i18n import tr
from farmer_card_studio.models import CardSettings, FarmerRecord, LandRow, PhotoData
from farmer_card_studio.qr_utils import build_farmer_id_qr_matrix
from farmer_card_studio.validation import validate_record

# Brand palette: clean white, soft mint, deep forest green (original OpenNext Studio theme)
COL_DARK_GREEN = QColor("#145A32")
COL_MID_GREEN = QColor("#1E7A46")
COL_LIGHT_GREEN = QColor("#2EA05F")
COL_MINT_BG = QColor("#ECF7F0")
COL_MINT_SOFT = QColor("#F5FBF7")
COL_MINT_BORDER = QColor("#A9D5B9")
COL_AMBER_ID = QColor("#9C4D00")
COL_TEXT_DARK = QColor("#15251C")
COL_TEXT_MUTED = QColor("#4A6355")
COL_WHITE = QColor("#FFFFFF")
COL_ALERT_RED = QColor("#B42318")


@dataclass
class BackPagePlan:
    """Layout plan for one Back or Continuation page."""

    page_number: int  # 1-based among back+continuation sheets
    total_back_pages: int
    rows: List[LandRow]
    is_continuation: bool
    show_common_location: bool
    common_location_text: str
    show_totals: bool
    table_headers: List[str]
    col_widths_mm: List[float]
    row_heights_mm: List[float]


def mask_mobile_number(mobile: str) -> str:
    s = (mobile or "").strip()
    if len(s) <= 4:
        return s
    return "X" * (len(s) - 4) + s[-4:]


def _mm_to_px(mm: float, px_per_mm: float) -> float:
    return mm * px_per_mm


def _font_mm(mm_size: float, *, bold: bool = False, script: str = "auto", text: str = "") -> QFont:
    """Create a DPI-independent QFont sized strictly in card logical units.

    Because render_front_card / render_back_card_page scale QPainter uniformly onto
    target_rect from logical point coordinates (72 pt = 25.4 mm), using setPointSizeF
    on high-DPI QImage/QPdfWriter double-multiplies by device DPI. Using setPixelSize
    at 1 logical unit = 1 pt guarantees identical output across Preview, QImage
    (300/600 DPI), QPdfWriter, and QPrinter!
    """
    pt_per_mm = 72.0 / 25.4
    font = make_shaped_font(10.0, bold=bold, script=script, text=text)
    font.setPixelSize(max(1, int(round(mm_size * pt_per_mm * 1.0))))
    return font


def _draw_mixed_line(
    painter: QPainter,
    rect_pt: QRectF,
    text: str,
    size_mm: float,
    color: QColor,
    *,
    bold: bool = False,
    script: str = "auto",
    align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    wrap: bool = False,
    shrink_to_fit: bool = False,
    min_size_mm: float = 1.45,
) -> float:
    """Draw shaped text inside a point-unit rect; optionally auto-shrink single line to fit."""
    # Draw in 4x logical supersampled font coordinates to avoid integer pixelSize rounding steps
    SCALE = 4.0
    pt_mm = 72.0 / 25.4
    eff_mm = size_mm
    font = make_shaped_font(10.0, bold=bold, script=script, text=text)
    font.setPixelSize(max(1, int(round(eff_mm * pt_mm * SCALE))))
    fm = QFontMetricsF(font)
    if shrink_to_fit and not wrap and text:
        while eff_mm > min_size_mm and fm.horizontalAdvance(text) > rect_pt.width() * SCALE * 0.98:
            eff_mm -= 0.12
            font.setPixelSize(max(1, int(round(eff_mm * pt_mm * SCALE))))
            fm = QFontMetricsF(font)

    painter.save()
    painter.scale(1.0 / SCALE, 1.0 / SCALE)
    painter.setFont(font)
    painter.setPen(color)
    flags = int(align)
    if wrap:
        flags |= int(Qt.TextFlag.TextWordWrap)
    else:
        flags |= int(Qt.TextFlag.TextSingleLine)
    srect = QRectF(
        rect_pt.x() * SCALE,
        rect_pt.y() * SCALE,
        rect_pt.width() * SCALE,
        rect_pt.height() * SCALE,
    )
    bound = fm.boundingRect(srect, flags, text)
    painter.drawText(srect, flags, text)
    painter.restore()
    return bound.height() / SCALE


def _measure_wrapped_height_pt(
    text: str, width_pt: float, size_mm: float, *, bold: bool = False, script: str = "auto"
) -> float:
    if not text:
        return 0.0
    SCALE = 4.0
    pt_mm = 72.0 / 25.4
    font = make_shaped_font(10.0, bold=bold, script=script, text=text)
    font.setPixelSize(max(1, int(round(size_mm * pt_mm * SCALE))))
    fm = QFontMetricsF(font)
    rect = QRectF(0, 0, max(12.0, width_pt * SCALE), 8000.0)
    bound = fm.boundingRect(rect, int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft), text)
    return bound.height() / SCALE


def _draw_background_motif(painter: QPainter, w_pt: float, h_pt: float) -> None:
    """Original clean green/white geometric + botanical leaf motif (no govt seals)."""
    grad = QLinearGradient(0, 0, w_pt, h_pt)
    grad.setColorAt(0.0, COL_WHITE)
    grad.setColorAt(0.65, COL_MINT_SOFT)
    grad.setColorAt(1.0, QColor("#E0F2E7"))
    painter.fillRect(QRectF(0, 0, w_pt, h_pt), grad)

    # Subtle diagonal translucent mint ribbons
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(30, 122, 70, 14))
    ribbon = QPainterPath()
    ribbon.moveTo(w_pt * 0.58, 0)
    ribbon.lineTo(w_pt, 0)
    ribbon.lineTo(w_pt, h_pt * 0.48)
    ribbon.quadTo(w_pt * 0.72, h_pt * 0.30, w_pt * 0.58, 0)
    painter.drawPath(ribbon)

    # Simple stylized leaf mark in top-right corner
    painter.translate(w_pt * 0.915, h_pt * 0.19)
    painter.rotate(-22)
    painter.setBrush(QColor(46, 160, 95, 38))
    leaf = QPainterPath()
    leaf.moveTo(0, h_pt * 0.09)
    leaf.cubicTo(-w_pt * 0.045, h_pt * 0.02, -w_pt * 0.035, -h_pt * 0.09, 0, -h_pt * 0.12)
    leaf.cubicTo(w_pt * 0.035, -h_pt * 0.09, w_pt * 0.045, h_pt * 0.02, 0, h_pt * 0.09)
    painter.drawPath(leaf)
    painter.restore()

    # Outer crisp hairline border
    painter.setPen(QPen(COL_MID_GREEN, 0.35 * (72.0 / 25.4)))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    r = 1.6 * (72.0 / 25.4)
    painter.drawRoundedRect(QRectF(0.6, 0.6, w_pt - 1.2, h_pt - 1.2), r, r)


def _draw_header_bar(
    painter: QPainter,
    w_pt: float,
    h_pt: float,
    lang: str,
    *,
    right_tag: str = "",
) -> float:
    """Draw top dark-green stripe and brand title; return bottom Y in pt."""
    pt_mm = 72.0 / 25.4
    bar_h = 8.4 * pt_mm
    grad = QLinearGradient(0, 0, w_pt, 0)
    grad.setColorAt(0.0, COL_DARK_GREEN)
    grad.setColorAt(1.0, COL_MID_GREEN)
    painter.fillRect(QRectF(0, 0, w_pt, bar_h), grad)

    # Subtle golden accent rule under header
    painter.fillRect(QRectF(0, bar_h, w_pt, 0.75 * pt_mm), QColor("#D49B2A"))

    # Small original leaf emblem icon
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#A3E4B8"))
    cx, cy = 4.6 * pt_mm, bar_h * 0.50
    emblem = QPainterPath()
    emblem.moveTo(cx, cy + 2.3 * pt_mm)
    emblem.cubicTo(cx - 2.2 * pt_mm, cy + 0.3 * pt_mm, cx - 1.6 * pt_mm, cy - 2.2 * pt_mm, cx, cy - 2.6 * pt_mm)
    emblem.cubicTo(cx + 1.6 * pt_mm, cy - 2.2 * pt_mm, cx + 2.2 * pt_mm, cy + 0.3 * pt_mm, cx, cy + 2.3 * pt_mm)
    painter.drawPath(emblem)
    painter.setPen(QPen(COL_DARK_GREEN, 0.28 * pt_mm))
    painter.drawLine(QPointF(cx, cy + 1.9 * pt_mm), QPointF(cx, cy - 1.5 * pt_mm))
    painter.restore()

    title_text = tr("card_title", lang)
    sub_text = tr("card_subtitle", lang)
    _draw_mixed_line(
        painter,
        QRectF(8.2 * pt_mm, 0.8 * pt_mm, w_pt * 0.52, 4.4 * pt_mm),
        title_text,
        3.2 if lang == "en" else 3.3,
        COL_WHITE,
        bold=True,
        script="bn" if lang == "bn" else "en",
    )
    _draw_mixed_line(
        painter,
        QRectF(8.2 * pt_mm, 4.7 * pt_mm, w_pt * 0.54, 3.0 * pt_mm),
        sub_text,
        1.75,
        QColor("#D9F2E2"),
        bold=False,
        script="bn" if lang == "bn" else "en",
    )

    if right_tag:
        _draw_mixed_line(
            painter,
            QRectF(w_pt * 0.54, 1.0 * pt_mm, w_pt * 0.43, bar_h - 2.0 * pt_mm),
            right_tag,
            2.1,
            QColor("#F9E79F"),
            bold=True,
            script="auto",
            align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
    else:
        badge = "OpenNext Studio"
        _draw_mixed_line(
            painter,
            QRectF(w_pt * 0.62, 1.6 * pt_mm, w_pt * 0.35, bar_h - 3.2 * pt_mm),
            badge,
            1.65,
            QColor("#D0ECDA"),
            bold=False,
            script="en",
            align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
    return bar_h + 0.75 * pt_mm


def _draw_footer_disclaimer(painter: QPainter, w_pt: float, h_pt: float, lang: str) -> float:
    """Draw required personal-use disclaimer bar along bottom; return top Y in pt."""
    pt_mm = 72.0 / 25.4
    foot_h = 5.0 * pt_mm
    top_y = h_pt - foot_h
    painter.fillRect(QRectF(0, top_y, w_pt, foot_h), COL_DARK_GREEN)
    text = tr("disclaimer_card", lang)
    _draw_mixed_line(
        painter,
        QRectF(2.5 * pt_mm, top_y, w_pt - 5.0 * pt_mm, foot_h),
        text,
        1.85 if lang == "en" else 2.0,
        COL_WHITE,
        bold=True,
        script="bn" if lang == "bn" else "en",
        align=Qt.AlignmentFlag.AlignCenter,
    )
    return top_y


def _draw_portrait(painter: QPainter, rect: QRectF, photo: PhotoData) -> None:
    pt_mm = 72.0 / 25.4
    radius = 1.4 * pt_mm
    painter.save()
    clip = QPainterPath()
    clip.addRoundedRect(rect, radius, radius)
    painter.setClipPath(clip)
    painter.fillRect(rect, QColor("#E7F2EB"))

    if photo.is_present():
        qimg = QImage.fromData(QByteArray(photo.image_bytes))
        if not qimg.isNull():
            if photo.rotation_deg % 360 != 0:
                tf = QTransform().rotate(photo.rotation_deg % 360)
                qimg = qimg.transformed(tf, Qt.TransformationMode.SmoothTransformation)
            # Aspect-ratio-preserving cover crop with safe zoom and offset
            iw, ih = float(qimg.width()), float(qimg.height())
            rw, rh = rect.width(), rect.height()
            base_scale = max(rw / max(1.0, iw), rh / max(1.0, ih))
            eff_scale = base_scale * max(0.5, min(3.0, photo.zoom))
            draw_w = iw * eff_scale
            draw_h = ih * eff_scale
            cx = rect.center().x() + photo.offset_x * (rw * 0.45)
            cy = rect.center().y() + photo.offset_y * (rh * 0.45)
            target = QRectF(cx - draw_w / 2.0, cy - draw_h / 2.0, draw_w, draw_h)
            painter.drawImage(target, qimg)
            painter.restore()
            painter.setPen(QPen(COL_MID_GREEN, 0.35 * pt_mm))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, radius, radius)
            return

    # Neutral silhouette placeholder when no photo present
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#A3C2AF"))
    head_r = rect.width() * 0.22
    painter.drawEllipse(QPointF(rect.center().x(), rect.top() + rect.height() * 0.36), head_r, head_r)
    shoulders = QPainterPath()
    shoulders.moveTo(rect.left() + rect.width() * 0.12, rect.bottom())
    shoulders.quadTo(rect.center().x(), rect.top() + rect.height() * 0.56, rect.right() - rect.width() * 0.12, rect.bottom())
    shoulders.closeSubpath()
    painter.drawPath(shoulders)
    painter.restore()

    painter.setPen(QPen(COL_MINT_BORDER, 0.35 * pt_mm))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(rect, radius, radius)


def _draw_qr_code(painter: QPainter, rect: QRectF, farmer_id: str, lang: str) -> None:
    pt_mm = 72.0 / 25.4
    matrix = build_farmer_id_qr_matrix(farmer_id)
    if not matrix:
        return
    n = len(matrix)
    caption_h = 2.6 * pt_mm
    qr_size = min(rect.width(), rect.height() - caption_h)
    qx = rect.center().x() - qr_size / 2.0
    qy = rect.top()
    qr_rect = QRectF(qx, qy, qr_size, qr_size)

    painter.save()
    painter.fillRect(qr_rect, COL_WHITE)
    painter.setPen(QPen(COL_MINT_BORDER, 0.2 * pt_mm))
    painter.drawRect(qr_rect)
    cell = qr_size / n
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#0D1F15"))
    for r in range(n):
        for c in range(n):
            if matrix[r][c]:
                painter.drawRect(QRectF(qx + c * cell, qy + r * cell, cell + 0.04, cell + 0.04))
    painter.restore()

    _draw_mixed_line(
        painter,
        QRectF(rect.left() - 1.5 * pt_mm, qy + qr_size + 0.3 * pt_mm, rect.width() + 3.0 * pt_mm, caption_h),
        tr("card_qr_caption", lang),
        1.45,
        COL_TEXT_MUTED,
        bold=False,
        script="bn" if lang == "bn" else "en",
        align=Qt.AlignmentFlag.AlignCenter,
    )


def render_front_card(
    painter: QPainter,
    target_rect: QRectF,
    record: FarmerRecord,
    settings: CardSettings,
) -> None:
    """Render the Front side scaled cleanly onto target_rect."""
    register_bundled_fonts()
    pt_mm = 72.0 / 25.4
    w_pt = settings.width_mm * pt_mm
    h_pt = settings.height_mm * pt_mm
    lang = settings.card_language

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    painter.translate(target_rect.topLeft())
    painter.scale(target_rect.width() / w_pt, target_rect.height() / h_pt)

    _draw_background_motif(painter, w_pt, h_pt)
    hdr_bottom = _draw_header_bar(painter, w_pt, h_pt, lang)
    foot_top = _draw_footer_disclaimer(painter, w_pt, h_pt, lang)

    # Portrait box on left
    photo_rect = QRectF(3.3 * pt_mm, hdr_bottom + 2.6 * pt_mm, 19.5 * pt_mm, 24.0 * pt_mm)
    _draw_portrait(painter, photo_rect, record.photo)

    # Optional QR box on right ONLY if enabled AND review_confirmed AND farmer_id valid
    val = validate_record(record)
    show_qr = bool(settings.include_qr and record.review_confirmed and val.farmer_id_valid)
    text_right = w_pt - 3.3 * pt_mm
    if show_qr:
        qr_w = 16.5 * pt_mm
        qr_rect = QRectF(w_pt - qr_w - 3.1 * pt_mm, hdr_bottom + 6.8 * pt_mm, qr_w, 19.2 * pt_mm)
        _draw_qr_code(painter, qr_rect, record.get("farmer_id"), lang)
        text_right = qr_rect.left() - 2.2 * pt_mm

    # Details column next to photo
    tx = photo_rect.right() + 3.0 * pt_mm
    tw = max(10.0, text_right - tx)
    cur_y = hdr_bottom + 2.4 * pt_mm

    name_en = record.get("farmer_name_en").strip()
    name_local = record.get("farmer_name_local").strip()

    if name_en:
        _draw_mixed_line(
            painter,
            QRectF(tx, cur_y, tw, 4.4 * pt_mm),
            name_en,
            2.95,
            COL_TEXT_DARK,
            bold=True,
            script="en",
            shrink_to_fit=True,
            min_size_mm=1.8,
        )
        cur_y += 4.2 * pt_mm
    if name_local:
        _draw_mixed_line(
            painter,
            QRectF(tx, cur_y, tw, 4.2 * pt_mm),
            name_local,
            2.65,
            COL_DARK_GREEN,
            bold=True,
            script="auto",
            shrink_to_fit=True,
            min_size_mm=1.7,
        )
        cur_y += 4.0 * pt_mm

    # Neutral divider line
    painter.setPen(QPen(COL_MINT_BORDER, 0.25 * pt_mm))
    painter.drawLine(QPointF(tx, cur_y + 0.4 * pt_mm), QPointF(text_right, cur_y + 0.4 * pt_mm))
    cur_y += 1.4 * pt_mm

    # Build optional info rows (hide blank rows cleanly; never invent relationship)
    info_rows: List[Tuple[str, str]] = []
    rel = record.get("relationship").strip()
    id_en = record.get("identifier_name_en").strip()
    id_local = record.get("identifier_name_local").strip()
    id_display = id_en or id_local
    if id_display:
        id_label = rel if rel else tr("card_identifier", lang)
        info_rows.append((id_label, id_display))

    dob = record.get("dob").strip()
    if dob:
        info_rows.append((tr("card_dob", lang), dob))
    gender = record.get("gender").strip()
    if gender:
        info_rows.append((tr("card_gender", lang), gender))
    mobile = record.get("mobile").strip()
    if mobile:
        mob_disp = mask_mobile_number(mobile) if settings.mask_mobile else mobile
        info_rows.append((tr("card_mobile", lang), mob_disp))
    aadhaar_last4 = record.get("aadhaar_last4").strip()
    if settings.show_aadhaar_last4 and aadhaar_last4:
        info_rows.append((tr("card_aadhaar", lang), f"XXXX XXXX {aadhaar_last4}"))

    label_w = 14.5 * pt_mm if lang == "bn" else 13.5 * pt_mm
    for lbl, val_txt in info_rows:
        if cur_y + 3.4 * pt_mm > foot_top - 8.2 * pt_mm:
            break
        _draw_mixed_line(
            painter,
            QRectF(tx, cur_y, label_w - 0.8 * pt_mm, 3.2 * pt_mm),
            f"{lbl}:",
            1.8,
            COL_TEXT_MUTED,
            bold=True,
            script="bn" if (lang == "bn" and not lbl.endswith("/O")) else "auto",
            shrink_to_fit=True,
            min_size_mm=1.4,
        )
        _draw_mixed_line(
            painter,
            QRectF(tx + label_w, cur_y, max(6.0, tw - label_w), 3.2 * pt_mm),
            val_txt,
            1.95,
            COL_TEXT_DARK,
            bold=False,
            script="auto",
            shrink_to_fit=True,
            min_size_mm=1.35,
        )
        cur_y += 3.35 * pt_mm

    # Prominent Farmer ID pill near bottom above disclaimer
    id_bar_h = 6.2 * pt_mm
    id_bar_y = foot_top - id_bar_h - 1.7 * pt_mm
    id_bar_rect = QRectF(3.3 * pt_mm, id_bar_y, w_pt - 6.6 * pt_mm, id_bar_h)
    painter.setPen(QPen(COL_MINT_BORDER, 0.3 * pt_mm))
    painter.setBrush(COL_MINT_BG)
    painter.drawRoundedRect(id_bar_rect, 1.3 * pt_mm, 1.3 * pt_mm)

    fid = record.get("farmer_id").strip() or "—"
    fid_label = tr("card_farmer_id", lang)
    _draw_mixed_line(
        painter,
        QRectF(id_bar_rect.left() + 2.2 * pt_mm, id_bar_rect.top(), 24.0 * pt_mm, id_bar_h),
        f"{fid_label}:",
        2.15,
        COL_DARK_GREEN,
        bold=True,
        script="bn" if lang == "bn" else "en",
    )
    _draw_mixed_line(
        painter,
        QRectF(id_bar_rect.left() + 26.5 * pt_mm, id_bar_rect.top(), id_bar_rect.width() - 28.5 * pt_mm, id_bar_h),
        fid,
        3.25 if len(fid) <= 14 else 2.55,
        COL_AMBER_ID if fid != "—" else COL_ALERT_RED,
        bold=True,
        script="en",
        align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    )

    painter.restore()


def _common_location_info(rows: List[LandRow]) -> Tuple[bool, str]:
    non_blank = [r for r in rows if not r.is_completely_blank()]
    if not non_blank:
        return False, ""
    states = {r.get("state").strip() for r in non_blank}
    dists = {r.get("district").strip() for r in non_blank}
    subs = {r.get("sub_district").strip() for r in non_blank}
    vills = {r.get("village").strip() for r in non_blank}
    if len(states) == 1 and len(dists) == 1 and len(subs) == 1 and len(vills) == 1:
        parts = [next(iter(vills)), next(iter(subs)), next(iter(dists)), next(iter(states))]
        txt = ", ".join(p for p in parts if p)
        return bool(txt), txt
    return False, ""


def plan_back_pages(record: FarmerRecord, settings: CardSettings) -> List[BackPagePlan]:
    """Paginate land rows strictly using measured wrapped heights (never silently truncate)."""
    register_bundled_fonts()
    pt_mm = 72.0 / 25.4
    w_mm = settings.width_mm
    h_mm = settings.height_mm
    rows = [r for r in record.land_rows if not r.is_completely_blank()]

    has_common, common_loc = _common_location_info(rows)
    # Decide whether to group common location above table to give rows maximum breathing room
    group_common = has_common and len(rows) >= 2

    margin_x = 3.0
    table_w_mm = w_mm - margin_x * 2
    if group_common:
        headers = ["S.No", "S/S", "Owner", "Assigned (ha)", "Total (ha)"]
        fracs = [0.14, 0.08, 0.30, 0.24, 0.24]
    else:
        headers = ["State", "Dist.", "Sub-Dist.", "Village", "S.No", "S/S", "Assigned (ha)"]
        fracs = [0.15, 0.14, 0.14, 0.19, 0.10, 0.07, 0.21]
    col_widths_mm = [table_w_mm * f for f in fracs]

    hdr_bar_mm = 9.15
    foot_mm = 5.0
    tbl_hdr_mm = 4.2
    totals_mm = 5.2

    def _row_text_values(r: LandRow) -> List[str]:
        if group_common:
            return [
                r.get("survey_no"),
                r.get("sub_survey_no"),
                r.get("owner_name"),
                r.get("assigned_area_ha"),
                r.get("total_area_ha"),
            ]
        return [
            r.get("state"),
            r.get("district"),
            r.get("sub_district"),
            r.get("village"),
            r.get("survey_no"),
            r.get("sub_survey_no"),
            r.get("assigned_area_ha"),
        ]

    font_mm = 1.65 if group_common else 1.48
    row_heights: List[float] = []
    for r in rows:
        vals = _row_text_values(r)
        max_h_pt = 3.4 * pt_mm
        for val, cw_mm in zip(vals, col_widths_mm):
            if not val:
                continue
            ht = _measure_wrapped_height_pt(val, (cw_mm - 1.2) * pt_mm, font_mm)
            max_h_pt = max(max_h_pt, ht + 1.1 * pt_mm)
        row_heights.append(max_h_pt / pt_mm)

    # Available height on Back page 1 (includes Address block) vs Continuation pages
    addr_en = record.get("address_en").strip()
    addr_local = record.get("address_local").strip()
    addr_text = addr_en + (f" | {addr_local}" if addr_local else "")
    addr_h_mm = 0.0
    if addr_text:
        addr_h_mm = max(
            4.5,
            _measure_wrapped_height_pt(addr_text, (table_w_mm - 13.0) * pt_mm, 1.75) / pt_mm + 1.8,
        )
    common_h_mm = 3.9 if group_common else 0.0

    cap_first_mm = h_mm - hdr_bar_mm - foot_mm - 2.0 - addr_h_mm - common_h_mm - tbl_hdr_mm - totals_mm - 1.4
    cap_cont_mm = h_mm - hdr_bar_mm - foot_mm - 2.0 - common_h_mm - tbl_hdr_mm - totals_mm - 1.4
    cap_first_mm = max(8.0, cap_first_mm)
    cap_cont_mm = max(12.0, cap_cont_mm)

    # Pack rows greedily without ever dropping any row
    chunks: List[Tuple[List[LandRow], List[float], bool]] = []
    if not rows:
        chunks.append(([], [], False))
    else:
        idx = 0
        page_idx = 0
        while idx < len(rows):
            cap = cap_first_mm if page_idx == 0 else cap_cont_mm
            used = 0.0
            c_rows: List[LandRow] = []
            c_hs: List[float] = []
            while idx < len(rows):
                rh = row_heights[idx]
                if c_rows and used + rh > cap:
                    break
                c_rows.append(rows[idx])
                c_hs.append(rh)
                used += rh
                idx += 1
            chunks.append((c_rows, c_hs, page_idx > 0))
            page_idx += 1

    total_p = len(chunks)
    plans: List[BackPagePlan] = []
    for i, (c_rows, c_hs, is_cont) in enumerate(chunks):
        plans.append(
            BackPagePlan(
                page_number=i + 1,
                total_back_pages=total_p,
                rows=c_rows,
                is_continuation=is_cont,
                show_common_location=group_common,
                common_location_text=common_loc,
                show_totals=(i == total_p - 1),
                table_headers=headers,
                col_widths_mm=col_widths_mm,
                row_heights_mm=c_hs,
            )
        )
    return plans


def render_back_card_page(
    painter: QPainter,
    target_rect: QRectF,
    record: FarmerRecord,
    settings: CardSettings,
    plan: BackPagePlan,
) -> None:
    """Render one Back or Continuation sheet page onto target_rect."""
    register_bundled_fonts()
    pt_mm = 72.0 / 25.4
    w_pt = settings.width_mm * pt_mm
    h_pt = settings.height_mm * pt_mm
    lang = settings.card_language

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    painter.translate(target_rect.topLeft())
    painter.scale(target_rect.width() / w_pt, target_rect.height() / h_pt)

    _draw_background_motif(painter, w_pt, h_pt)
    right_tag = ""
    if plan.total_back_pages > 1:
        label = tr("card_continuation", lang) if plan.is_continuation else tr("side_back", lang)
        right_tag = f"{label} ({plan.page_number}/{plan.total_back_pages})"
    hdr_bottom = _draw_header_bar(painter, w_pt, h_pt, lang, right_tag=right_tag)
    foot_top = _draw_footer_disclaimer(painter, w_pt, h_pt, lang)

    margin_x = 3.0 * pt_mm
    content_w = w_pt - margin_x * 2
    cur_y = hdr_bottom + 1.5 * pt_mm

    # Address on first back page only
    if not plan.is_continuation:
        addr_en = record.get("address_en").strip()
        addr_local = record.get("address_local").strip()
        addr_text = addr_en + (f" | {addr_local}" if addr_local else "")
        if addr_text:
            lbl_w = 13.0 * pt_mm
            _draw_mixed_line(
                painter,
                QRectF(margin_x, cur_y, lbl_w, 3.6 * pt_mm),
                f"{tr('card_address', lang)}:",
                1.75,
                COL_DARK_GREEN,
                bold=True,
                script="bn" if lang == "bn" else "en",
            )
            ah = _measure_wrapped_height_pt(addr_text, content_w - lbl_w, 1.75)
            box_h = max(3.6 * pt_mm, ah + 0.6 * pt_mm)
            _draw_mixed_line(
                painter,
                QRectF(margin_x + lbl_w, cur_y, content_w - lbl_w, box_h),
                addr_text,
                1.75,
                COL_TEXT_DARK,
                bold=False,
                script="auto",
                align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                wrap=True,
            )
            cur_y += box_h + 1.1 * pt_mm

    # Grouped common location pill when rows share same State/Dist/Sub-Dist/Village
    if plan.show_common_location and plan.common_location_text:
        pill_h = 3.3 * pt_mm
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(COL_MINT_BG)
        painter.drawRoundedRect(QRectF(margin_x, cur_y, content_w, pill_h), 0.7 * pt_mm, 0.7 * pt_mm)
        _draw_mixed_line(
            painter,
            QRectF(margin_x + 1.4 * pt_mm, cur_y, content_w - 2.8 * pt_mm, pill_h),
            plan.common_location_text,
            1.6,
            COL_DARK_GREEN,
            bold=True,
            script="en",
        )
        cur_y += pill_h + 0.8 * pt_mm

    # Land table header
    tbl_hdr_h = 4.0 * pt_mm
    painter.fillRect(QRectF(margin_x, cur_y, content_w, tbl_hdr_h), COL_MID_GREEN)
    cx = margin_x
    col_ws_pt = [cw * pt_mm for cw in plan.col_widths_mm]
    for hdr_txt, cw_pt in zip(plan.table_headers, col_ws_pt):
        _draw_mixed_line(
            painter,
            QRectF(cx + 0.6 * pt_mm, cur_y, cw_pt - 1.2 * pt_mm, tbl_hdr_h),
            hdr_txt,
            1.48 if len(plan.table_headers) > 5 else 1.62,
            COL_WHITE,
            bold=True,
            script="en",
            align=Qt.AlignmentFlag.AlignCenter,
        )
        cx += cw_pt
    cur_y += tbl_hdr_h

    # Table data rows
    font_mm = 1.65 if plan.show_common_location else 1.48
    if not plan.rows:
        empty_h = 6.0 * pt_mm
        painter.setPen(QPen(COL_MINT_BORDER, 0.2 * pt_mm))
        painter.setBrush(COL_WHITE)
        painter.drawRect(QRectF(margin_x, cur_y, content_w, empty_h))
        _draw_mixed_line(
            painter,
            QRectF(margin_x, cur_y, content_w, empty_h),
            "—",
            1.8,
            COL_TEXT_MUTED,
            align=Qt.AlignmentFlag.AlignCenter,
        )
        cur_y += empty_h
    else:
        for r_idx, (row, rh_mm) in enumerate(zip(plan.rows, plan.row_heights_mm)):
            rh_pt = rh_mm * pt_mm
            bg = COL_WHITE if r_idx % 2 == 0 else COL_MINT_SOFT
            painter.fillRect(QRectF(margin_x, cur_y, content_w, rh_pt), bg)
            painter.setPen(QPen(COL_MINT_BORDER, 0.16 * pt_mm))
            painter.drawRect(QRectF(margin_x, cur_y, content_w, rh_pt))

            if plan.show_common_location:
                vals = [
                    row.get("survey_no"),
                    row.get("sub_survey_no"),
                    row.get("owner_name"),
                    row.get("assigned_area_ha"),
                    row.get("total_area_ha"),
                ]
            else:
                vals = [
                    row.get("state"),
                    row.get("district"),
                    row.get("sub_district"),
                    row.get("village"),
                    row.get("survey_no"),
                    row.get("sub_survey_no"),
                    row.get("assigned_area_ha"),
                ]
            cx = margin_x
            for c_idx, (v_txt, cw_pt) in enumerate(zip(vals, col_ws_pt)):
                if c_idx > 0:
                    painter.setPen(QPen(COL_MINT_BORDER, 0.12 * pt_mm))
                    painter.drawLine(QPointF(cx, cur_y), QPointF(cx, cur_y + rh_pt))
                is_area = "ha" in plan.table_headers[c_idx].lower()
                _draw_mixed_line(
                    painter,
                    QRectF(cx + 0.55 * pt_mm, cur_y + 0.25 * pt_mm, cw_pt - 1.1 * pt_mm, rh_pt - 0.5 * pt_mm),
                    v_txt or "",
                    font_mm,
                    COL_DARK_GREEN if is_area else COL_TEXT_DARK,
                    bold=is_area,
                    script="auto",
                    align=(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    if is_area
                    else (Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter),
                    wrap=True,
                )
                cx += cw_pt
            cur_y += rh_pt

    # Totals summary bar on the final back/continuation sheet
    if plan.show_totals:
        val = validate_record(record)
        bar_h = 4.8 * pt_mm
        bar_y = min(foot_top - bar_h - 1.1 * pt_mm, max(cur_y + 1.0 * pt_mm, foot_top - bar_h - 1.1 * pt_mm))
        painter.setPen(QPen(COL_MINT_BORDER, 0.25 * pt_mm))
        painter.setBrush(COL_MINT_BG)
        painter.drawRoundedRect(QRectF(margin_x, bar_y, content_w, bar_h), 0.9 * pt_mm, 0.9 * pt_mm)
        count_txt = f"{tr('card_plot_count', lang)}: {val.row_count}"
        sum_txt = f"{tr('card_total_assigned', lang)}: {val.assigned_sum_ha}"
        _draw_mixed_line(
            painter,
            QRectF(margin_x + 2.0 * pt_mm, bar_y, content_w * 0.36, bar_h),
            count_txt,
            1.75,
            COL_DARK_GREEN,
            bold=True,
            script="bn" if lang == "bn" else "en",
            shrink_to_fit=True,
            min_size_mm=1.35,
        )
        _draw_mixed_line(
            painter,
            QRectF(margin_x + content_w * 0.36, bar_y, content_w * 0.62, bar_h),
            sum_txt,
            1.78,
            COL_ALERT_RED if val.total_matches is False else COL_DARK_GREEN,
            bold=True,
            script="bn" if lang == "bn" else "en",
            align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            shrink_to_fit=True,
            min_size_mm=1.35,
        )

    painter.restore()


def draw_crop_marks(painter: QPainter, card_rect_pt: QRectF, length_mm: float = 3.5, gap_mm: float = 1.2) -> None:
    pt_mm = 72.0 / 25.4
    L = length_mm * pt_mm
    G = gap_mm * pt_mm
    painter.save()
    painter.setPen(QPen(QColor("#333333"), 0.18 * pt_mm))
    x0, y0, x1, y1 = card_rect_pt.left(), card_rect_pt.top(), card_rect_pt.right(), card_rect_pt.bottom()
    # Top-left
    painter.drawLine(QPointF(x0 - G - L, y0), QPointF(x0 - G, y0))
    painter.drawLine(QPointF(x0, y0 - G - L), QPointF(x0, y0 - G))
    # Top-right
    painter.drawLine(QPointF(x1 + G, y0), QPointF(x1 + G + L, y0))
    painter.drawLine(QPointF(x1, y0 - G - L), QPointF(x1, y0 - G))
    # Bottom-left
    painter.drawLine(QPointF(x0 - G - L, y1), QPointF(x0 - G, y1))
    painter.drawLine(QPointF(x0, y1 + G), QPointF(x0, y1 + G + L))
    # Bottom-right
    painter.drawLine(QPointF(x1 + G, y1), QPointF(x1 + G + L, y1))
    painter.drawLine(QPointF(x1, y1 + G), QPointF(x1, y1 + G + L))
    painter.restore()


def render_alignment_test_sheet(
    painter: QPainter,
    page_rect_pt: QRectF,
    settings: CardSettings,
) -> None:
    """Render an A4 calibration sheet with mm grid & card outlines for Epson L8050 tray tuning."""
    register_bundled_fonts()
    pt_mm = 72.0 / 25.4
    painter.save()
    painter.fillRect(page_rect_pt, COL_WHITE)

    # Light 10 mm calibration grid
    painter.setPen(QPen(QColor("#D0DDD5"), 0.15 * pt_mm))
    x = 0.0
    while x <= page_rect_pt.width():
        painter.drawLine(QPointF(x, 0), QPointF(x, page_rect_pt.height()))
        x += 10.0 * pt_mm
    y = 0.0
    while y <= page_rect_pt.height():
        painter.drawLine(QPointF(0, y), QPointF(page_rect_pt.width(), y))
        y += 10.0 * pt_mm

    _draw_mixed_line(
        painter,
        QRectF(12 * pt_mm, 8 * pt_mm, page_rect_pt.width() - 24 * pt_mm, 8 * pt_mm),
        "Farmer Card Studio — Actual-Size Alignment Test Sheet (100% / No Scaling)",
        3.6,
        COL_DARK_GREEN,
        bold=True,
        script="en",
    )
    _draw_mixed_line(
        painter,
        QRectF(12 * pt_mm, 15 * pt_mm, page_rect_pt.width() - 24 * pt_mm, 7 * pt_mm),
        f"Card Target: {settings.width_mm:.2f} x {settings.height_mm:.2f} mm  |  "
        f"Front Offset: ({settings.front_offset_x_mm:+.1f}, {settings.front_offset_y_mm:+.1f}) mm  |  "
        f"Back Offset: ({settings.back_offset_x_mm:+.1f}, {settings.back_offset_y_mm:+.1f}) mm",
        2.5,
        COL_TEXT_MUTED,
        script="en",
    )

    # Draw Front & Back outlines at actual CR80 dimensions side-by-side
    cw = settings.width_mm * pt_mm
    ch = settings.height_mm * pt_mm
    gap = 12.0 * pt_mm
    total_w = cw * 2 + gap
    start_x = (page_rect_pt.width() - total_w) / 2.0
    start_y = 32.0 * pt_mm

    front_rect = QRectF(
        start_x + settings.front_offset_x_mm * pt_mm,
        start_y + settings.front_offset_y_mm * pt_mm,
        cw,
        ch,
    )
    back_rect = QRectF(
        start_x + cw + gap + settings.back_offset_x_mm * pt_mm,
        start_y + settings.back_offset_y_mm * pt_mm,
        cw,
        ch,
    )
    for label, r in (("FRONT", front_rect), ("BACK", back_rect)):
        painter.setPen(QPen(COL_DARK_GREEN, 0.45 * pt_mm, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(r)
        draw_crop_marks(painter, r)
        # Center crosshair
        cx, cy = r.center().x(), r.center().y()
        painter.setPen(QPen(COL_ALERT_RED, 0.25 * pt_mm))
        painter.drawLine(QPointF(cx - 5 * pt_mm, cy), QPointF(cx + 5 * pt_mm, cy))
        painter.drawLine(QPointF(cx, cy - 5 * pt_mm), QPointF(cx, cy + 5 * pt_mm))
        _draw_mixed_line(
            painter,
            QRectF(r.left(), r.top() + 4 * pt_mm, r.width(), 6 * pt_mm),
            f"{label} ({settings.width_mm:.2f} × {settings.height_mm:.2f} mm)",
            2.6,
            COL_DARK_GREEN,
            bold=True,
            script="en",
            align=Qt.AlignmentFlag.AlignCenter,
        )

    # 100 mm ruler bar to verify printer driver did not scale the page
    ry = start_y + ch + 22.0 * pt_mm
    rx = start_x
    painter.setPen(QPen(COL_TEXT_DARK, 0.45 * pt_mm))
    painter.drawLine(QPointF(rx, ry), QPointF(rx + 100.0 * pt_mm, ry))
    for mm in range(0, 101, 10):
        tick_h = 4.0 * pt_mm if mm % 50 == 0 else 2.2 * pt_mm
        painter.drawLine(QPointF(rx + mm * pt_mm, ry - tick_h), QPointF(rx + mm * pt_mm, ry + tick_h))
    _draw_mixed_line(
        painter,
        QRectF(rx, ry + 5 * pt_mm, 120 * pt_mm, 6 * pt_mm),
        "Measure with ruler: line above must equal exactly 100.0 mm",
        2.3,
        COL_TEXT_DARK,
        script="en",
    )
    painter.restore()


def render_card_to_qimage(
    record: FarmerRecord,
    settings: CardSettings,
    side: str,
    *,
    dpi: Optional[int] = None,
    plan: Optional[BackPagePlan] = None,
    white_background: bool = False,
) -> QImage:
    """Render Front or Back/Continuation card to an exact-DPI QImage."""
    eff_dpi = dpi if dpi is not None else settings.export_dpi
    px_w, px_h = settings.pixel_size(eff_dpi)
    fmt = QImage.Format.Format_RGB32 if white_background else QImage.Format.Format_ARGB32
    img = QImage(px_w, px_h, fmt)
    img.fill(COL_WHITE if white_background else Qt.GlobalColor.transparent)
    # Physical resolution metadata in dots per meter (exact!)
    dpm = int(round(eff_dpi / 0.0254))
    img.setDotsPerMeterX(dpm)
    img.setDotsPerMeterY(dpm)

    painter = QPainter(img)
    try:
        target = QRectF(0, 0, float(px_w), float(px_h))
        if side == "front":
            render_front_card(painter, target, record, settings)
        else:
            p = plan or plan_back_pages(record, settings)[0]
            render_back_card_page(painter, target, record, settings, p)
    finally:
        painter.end()
    return img
