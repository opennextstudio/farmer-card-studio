"""Export routines for actual-size PDF, A4 side-by-side PDF, PNG, and JPEG with reopen verification."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List

import pypdfium2 as pdfium
from PIL import Image
from PySide6.QtCore import QMarginsF, QRectF, QSizeF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter

from farmer_card_studio.logging_utils import get_logger
from farmer_card_studio.models import CardSettings, FarmerRecord
from farmer_card_studio.renderer.card_renderer import (
    draw_crop_marks,
    plan_back_pages,
    render_back_card_page,
    render_card_to_qimage,
    render_front_card,
)

_log = get_logger("renderer.exporter")


@dataclass
class ExportOutcome:
    success: bool
    files: List[str]
    page_count: int = 0
    error: str = ""


def default_neutral_stem(prefix: str = "farmer_card") -> str:
    """Return a neutral filename stem containing zero personal data."""
    return prefix


def _verify_file_reopens(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size == 0:
            return False
        ext = path.suffix.lower()
        if ext == ".pdf":
            doc = pdfium.PdfDocument(str(path))
            try:
                return len(doc) >= 1
            finally:
                doc.close()
        with Image.open(str(path)) as im:
            im.verify()
        return True
    except Exception:
        return False


def export_pdf(
    output_path: str,
    record: FarmerRecord,
    settings: CardSettings,
    *,
    a4_side_by_side: bool = False,
    crop_marks: bool = False,
    include_front: bool = True,
    include_back: bool = True,
) -> ExportOutcome:
    """Write vector-crisp PDF with embedded fonts and exact physical dimensions."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    pt_mm = 72.0 / 25.4
    writer = QPdfWriter(str(out))
    writer.setCreator("Farmer Card Studio - OpenNext Studio")
    writer.setTitle("Farmer Reference Card")
    writer.setResolution(300)

    back_plans = plan_back_pages(record, settings) if include_back else []

    if a4_side_by_side:
        page_size = QPageSize(QPageSize.PageSizeId.A4)
    else:
        page_size = QPageSize(QSizeF(settings.width_mm, settings.height_mm), QPageSize.Unit.Millimeter)

    layout = QPageLayout(
        page_size,
        QPageLayout.Orientation.Portrait if a4_side_by_side else QPageLayout.Orientation.Landscape,
        QMarginsF(0, 0, 0, 0),
        QPageLayout.Unit.Millimeter,
    )
    # Match orientation strictly to requested dimensions for actual-size pages
    if not a4_side_by_side:
        actual_orient = (
            QPageLayout.Orientation.Landscape
            if settings.width_mm >= settings.height_mm
            else QPageLayout.Orientation.Portrait
        )
        layout.setOrientation(actual_orient)
        if actual_orient == QPageLayout.Orientation.Landscape:
            page_size = QPageSize(
                QSizeF(settings.height_mm, settings.width_mm), QPageSize.Unit.Millimeter
            )
            layout = QPageLayout(
                page_size,
                QPageLayout.Orientation.Landscape,
                QMarginsF(0, 0, 0, 0),
                QPageLayout.Unit.Millimeter,
            )
    writer.setPageLayout(layout)

    # Note: QPdfWriter coordinates are in `resolution` DPI (300 DPI)
    px_per_mm = writer.resolution() / 25.4
    pages_written = 0

    painter = QPainter(writer)
    if not painter.isActive():
        return ExportOutcome(success=False, files=[], error="Could not initialize PDF writer.")

    try:
        if a4_side_by_side:
            a4_w_px = 210.0 * px_per_mm
            cw_px = settings.width_mm * px_per_mm
            ch_px = settings.height_mm * px_per_mm
            gap_px = 8.0 * px_per_mm
            total_w_px = cw_px * 2 + gap_px
            start_x = (a4_w_px - total_w_px) / 2.0
            start_y = 20.0 * px_per_mm

            if include_front and include_back and back_plans:
                front_rect = QRectF(start_x, start_y, cw_px, ch_px)
                back_rect = QRectF(start_x + cw_px + gap_px, start_y, cw_px, ch_px)
                render_front_card(painter, front_rect, record, settings)
                render_back_card_page(painter, back_rect, record, settings, back_plans[0])
                if crop_marks:
                    # Crop marks helper uses pt_mm; scale painter briefly
                    _draw_crop_marks_dpi(painter, front_rect, px_per_mm)
                    _draw_crop_marks_dpi(painter, back_rect, px_per_mm)
                pages_written += 1

                # Put any continuation sheets neatly 2 per row below or on new A4 pages
                for idx in range(1, len(back_plans)):
                    writer.newPage()
                    rect = QRectF(start_x, start_y, cw_px, ch_px)
                    render_back_card_page(painter, rect, record, settings, back_plans[idx])
                    if crop_marks:
                        _draw_crop_marks_dpi(painter, rect, px_per_mm)
                    pages_written += 1
            elif include_front:
                front_rect = QRectF(start_x, start_y, cw_px, ch_px)
                render_front_card(painter, front_rect, record, settings)
                if crop_marks:
                    _draw_crop_marks_dpi(painter, front_rect, px_per_mm)
                pages_written += 1
            elif include_back:
                for idx, plan in enumerate(back_plans):
                    if idx > 0:
                        writer.newPage()
                    rect = QRectF(start_x, start_y, cw_px, ch_px)
                    render_back_card_page(painter, rect, record, settings, plan)
                    if crop_marks:
                        _draw_crop_marks_dpi(painter, rect, px_per_mm)
                    pages_written += 1
        else:
            card_rect = QRectF(0, 0, settings.width_mm * px_per_mm, settings.height_mm * px_per_mm)
            first = True
            if include_front:
                render_front_card(painter, card_rect, record, settings)
                first = False
                pages_written += 1
            if include_back:
                for plan in back_plans:
                    if not first:
                        writer.newPage()
                    render_back_card_page(painter, card_rect, record, settings, plan)
                    first = False
                    pages_written += 1
    finally:
        painter.end()

    if not _verify_file_reopens(out):
        return ExportOutcome(success=False, files=[], error="Saved PDF could not be reopened.")

    _log.info("Exported PDF: pages=%d, a4_pair=%s", pages_written, a4_side_by_side)
    return ExportOutcome(success=True, files=[str(out)], page_count=pages_written)


def _draw_crop_marks_dpi(painter: QPainter, rect_px: QRectF, px_per_mm: float) -> None:
    pt_mm = 72.0 / 25.4
    scale = px_per_mm / pt_mm
    painter.save()
    painter.scale(scale, scale)
    scaled_rect = QRectF(
        rect_px.left() / scale,
        rect_px.top() / scale,
        rect_px.width() / scale,
        rect_px.height() / scale,
    )
    draw_crop_marks(painter, scaled_rect)
    painter.restore()


def export_images(
    base_path: str,
    record: FarmerRecord,
    settings: CardSettings,
    *,
    fmt: str = "png",  # "png" or "jpeg"
    include_front: bool = True,
    include_back: bool = True,
) -> ExportOutcome:
    """Export Front, Back, and any Continuation sheets as exact-DPI PNG or white-bg JPEG."""
    fmt_clean = fmt.lower().strip().lstrip(".")
    if fmt_clean == "jpg":
        fmt_clean = "jpeg"
    ext = ".jpg" if fmt_clean == "jpeg" else ".png"

    base = Path(base_path)
    stem = base.stem
    parent = base.parent
    parent.mkdir(parents=True, exist_ok=True)
    dpi = settings.export_dpi
    saved: List[str] = []

    single_only = include_front ^ include_back
    back_plans = plan_back_pages(record, settings) if include_back else []

    if include_front:
        path = parent / (f"{stem}{ext}" if single_only else f"{stem}_front{ext}")
        qimg = render_card_to_qimage(
            record, settings, "front", dpi=dpi, white_background=(fmt_clean == "jpeg")
        )
        ok = _save_qimage_with_dpi(qimg, path, fmt_clean, dpi, settings.jpeg_quality)
        if not ok or not _verify_file_reopens(path):
            return ExportOutcome(success=False, files=saved, error="Failed to save/verify front image.")
        saved.append(str(path))

    if include_back:
        for i, plan in enumerate(back_plans):
            if single_only and len(back_plans) == 1:
                path = parent / f"{stem}{ext}"
            elif i == 0:
                path = parent / f"{stem}_back{ext}"
            else:
                path = parent / f"{stem}_back_cont_{i + 1}{ext}"
            qimg = render_card_to_qimage(
                record, settings, "back", dpi=dpi, plan=plan, white_background=(fmt_clean == "jpeg")
            )
            ok = _save_qimage_with_dpi(qimg, path, fmt_clean, dpi, settings.jpeg_quality)
            if not ok or not _verify_file_reopens(path):
                return ExportOutcome(success=False, files=saved, error="Failed to save/verify back image.")
            saved.append(str(path))

    _log.info("Exported %d %s image(s) at %d DPI", len(saved), fmt_clean.upper(), dpi)
    return ExportOutcome(success=True, files=saved, page_count=len(saved))


def _save_qimage_with_dpi(qimg, path: Path, fmt_clean: str, dpi: int, jpeg_quality: int) -> bool:
    """Save QImage via Pillow so exact physical DPI metadata is guaranteed in PNG & JPEG."""
    from PySide6.QtCore import QBuffer, QIODevice
    import io

    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    qimg.save(buf, "PNG")
    raw = bytes(buf.data())
    buf.close()

    with Image.open(io.BytesIO(raw)) as im:
        if fmt_clean == "jpeg":
            if im.mode in ("RGBA", "LA"):
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im, mask=im.split()[-1])
                out_im = bg
            else:
                out_im = im.convert("RGB")
            out_im.save(
                str(path),
                format="JPEG",
                quality=max(80, min(100, jpeg_quality)),
                subsampling=0,
                dpi=(dpi, dpi),
            )
        else:
            im.save(str(path), format="PNG", dpi=(dpi, dpi))
    return True
