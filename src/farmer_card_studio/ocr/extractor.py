"""Main offline extraction pipeline for Farmer Registration Form PDFs."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

from farmer_card_studio.logging_utils import get_logger
from farmer_card_studio.models import (
    BBox,
    ExtractionMethod,
    ExtractionResult,
    FarmerRecord,
    FieldValue,
    PageInfo,
    UnmatchedTextItem,
)
from farmer_card_studio.ocr.annexure_parser import parse_annexure_page
from farmer_card_studio.ocr.image_ops import (
    crop_with_white_border,
    deskew_image,
    detect_dark_header_bands,
    detect_table_grid,
    preprocess_for_ocr,
    rotate_image_90s,
    to_gray,
)
from farmer_card_studio.ocr.pdf_inspect import (
    NativeWord,
    PdfOpenError,
    extract_native_words,
    inspect_pdf,
    render_pdf_page_bgr,
    save_page_preview_png,
)
from farmer_card_studio.ocr.photo_extractor import extract_portrait_photo
from farmer_card_studio.ocr.region_ocr import (
    clean_whitespace,
    normalize_numeric_str,
    ocr_labeled_cell_value,
    ocr_numeric_crop,
)
from farmer_card_studio.ocr.table_parser import parse_land_grid
from farmer_card_studio.ocr.tesseract_runner import OcrWord, TesseractRunner
from farmer_card_studio.temp_manager import TempSessionManager

_log = get_logger("ocr.extractor")

# Approximate normalized page-1 fallback hints for matching landscape template ONLY.
# Applied strictly after alignment and section-heading verification.
_TEMPLATE_HINTS: Dict[str, BBox] = {
    "enrollment_and_id": BBox(0.135, 0.108, 0.530, 0.218),
    "portrait": BBox(0.814, 0.135, 0.864, 0.223),
    "farmer_details": BBox(0.136, 0.258, 0.864, 0.343),
    "contact": BBox(0.136, 0.387, 0.864, 0.416),
    "residence": BBox(0.136, 0.460, 0.864, 0.533),
    "land_grid": BBox(0.136, 0.577, 0.864, 0.847),
    "totals": BBox(0.136, 0.860, 0.864, 0.891),
}

ProgressCallback = Callable[[int, int, str], None]
CancelCheck = Callable[[], bool]


def _method_enum(name: str) -> ExtractionMethod:
    mapping = {
        "native_text": ExtractionMethod.NATIVE_TEXT,
        "ocr_eng": ExtractionMethod.OCR_ENG,
        "ocr_ben": ExtractionMethod.OCR_BEN,
        "ocr_hin": ExtractionMethod.OCR_HIN,
        "ocr_mixed": ExtractionMethod.OCR_MIXED,
        "ocr_numeric_retry": ExtractionMethod.OCR_NUMERIC_RETRY,
        "region_ocr": ExtractionMethod.REGION_OCR,
        "manual": ExtractionMethod.MANUAL,
    }
    return mapping.get(name, ExtractionMethod.OCR_ENG)


def _read_dark_band_title(runner: TesseractRunner, page_img: np.ndarray, band: Tuple[int, int, int, int]) -> str:
    """Invert a dark section bar (white text on dark gray) and OCR its heading."""
    x0, y0, x1, y1 = band
    bw = x1 - x0
    bh = y1 - y0
    # Trim vertical/horizontal border noise slightly and focus on central heading area
    tx0 = x0 + int(bw * 0.20)
    tx1 = x1 - int(bw * 0.20)
    ty0 = y0 + max(2, int(bh * 0.08))
    ty1 = y1 - max(2, int(bh * 0.08))
    crop = to_gray(page_img[ty0:ty1, tx0:tx1])
    if crop.size == 0:
        return ""
    inv = cv2.bitwise_not(crop)
    # Force background (inverted dark gray ~170) to pure white and text (<100) to black
    _, thresh = cv2.threshold(inv, 120, 255, cv2.THRESH_BINARY)
    padded = cv2.copyMakeBorder(thresh, 14, 14, 24, 24, cv2.BORDER_CONSTANT, value=255)
    prep = preprocess_for_ocr(padded, scale=1.5, mode="gray")
    txt = runner.ocr_text(prep, lang="eng", psm=7)
    if not txt.strip():
        txt = runner.ocr_text(prep, lang="eng", psm=6)
    return clean_whitespace(txt).lower()


def _verify_page_template(runner: TesseractRunner, page_img: np.ndarray) -> Tuple[bool, Dict[str, Tuple[int, int, int, int]]]:
    """Locate dark section header bars and verify headings by OCR."""
    bands = detect_dark_header_bands(page_img)
    anchors: Dict[str, Tuple[int, int, int, int]] = {}
    for band in bands:
        title = _read_dark_band_title(runner, page_img, band)
        if "residential" in title or "residence" in title:
            anchors["residence"] = band
        elif "land" in title and ("ownership" in title or "detail" in title):
            anchors["land"] = band
        elif "contact" in title:
            anchors["contact"] = band
        elif "farmer" in title and "detail" in title:
            anchors["farmer_details"] = band
    matched = len(anchors) >= 3 or ("farmer_details" in anchors and "land" in anchors)
    return matched, anchors


def _extract_enrollment_and_id(
    runner: TesseractRunner,
    page_img: np.ndarray,
    region: Tuple[int, int, int, int],
    page_index: int,
    record: FarmerRecord,
) -> List[OcrWord]:
    """Extract Enrollment Number and Farmer ID from values strictly BELOW their labels."""
    h_img, w_img = page_img.shape[:2]
    x0, y0, x1, y1 = region
    crop = crop_with_white_border(page_img, region, pad_px=0, trim_border=0)
    prep = preprocess_for_ocr(crop, scale=1.6, mode="gray")
    words = runner.ocr_words(prep, lang="eng", psm=6)
    # Map word coordinates back to full page pixel coordinates
    mapped_words = [
        OcrWord(
            text=wd.text,
            left=x0 + int(round(wd.left / 1.6)),
            top=y0 + int(round(wd.top / 1.6)),
            width=int(round(wd.width / 1.6)),
            height=int(round(wd.height / 1.6)),
            conf=wd.conf,
            line_num=wd.line_num,
            block_num=wd.block_num,
            par_num=wd.par_num,
        )
        for wd in words
    ]

    # Group into lines sorted top to bottom
    lines_map: Dict[Tuple[int, int, int], List[OcrWord]] = {}
    for wd in mapped_words:
        lines_map.setdefault((wd.block_num, wd.par_num, wd.line_num), []).append(wd)
    ordered_lines: List[Tuple[int, int, int, int, str, List[OcrWord]]] = []
    for key in sorted(lines_map.keys()):
        lw = sorted(lines_map[key], key=lambda item: item.left)
        txt = " ".join(w.text for w in lw).strip()
        if not txt:
            continue
        lx0 = min(w.left for w in lw)
        ly0 = min(w.top for w in lw)
        lx1 = max(w.right for w in lw)
        ly1 = max(w.bottom for w in lw)
        ordered_lines.append((lx0, ly0, lx1, ly1, txt, lw))
    ordered_lines.sort(key=lambda item: item[1])

    def _read_value_below(line_idx: int, whitelist: str) -> Tuple[str, Optional[float], Optional[BBox], str]:
        if line_idx + 1 >= len(ordered_lines):
            return "", None, None, "ocr_eng"
        lx0, ly0, lx1, ly1, txt, lw = ordered_lines[line_idx + 1]
        # Skip if next line is another label instead of a value
        low = txt.lower()
        if "farmer id" in low or "enrollment" in low:
            return "", None, None, "ocr_eng"
        pad_x = 12
        pad_y = 6
        rx0 = max(x0, lx0 - pad_x)
        ry0 = max(y0, ly0 - pad_y)
        rx1 = min(x1, lx1 + pad_x)
        ry1 = min(y1, ly1 + pad_y)
        vcrop = crop_with_white_border(page_img, (rx0, ry0, rx1, ry1), pad_px=14, trim_border=0)
        res = ocr_numeric_crop(runner, vcrop, whitelist=whitelist, lang="eng")
        bbox = BBox.from_pixel_rect(rx0, ry0, rx1, ry1, w_img, h_img)
        if res.normalized:
            return res.normalized, res.confidence, bbox, res.method
        confs = [w.conf for w in lw if w.conf >= 0]
        avg = (sum(confs) / len(confs)) if confs else None
        return normalize_numeric_str(txt), avg, bbox, "ocr_eng"

    for idx, (lx0, ly0, lx1, ly1, txt, lw) in enumerate(ordered_lines):
        low = txt.lower()
        if "enrollment" in low or "enrolment" in low:
            val, conf, bbox, method = _read_value_below(
                idx, "0123456789_-/ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
            )
            if val:
                record.field("enrollment_number").set_extracted(
                    val,
                    val,
                    page=page_index,
                    bbox=bbox,
                    method=_method_enum(method),
                    confidence=conf,
                    uncertain=conf is None or conf < 72.0,
                )
        elif re.search(r"\bfarmer\s*id\b", low):
            val, conf, bbox, method = _read_value_below(idx, "0123456789")
            # Keep strictly numeric Farmer ID string; never substitute enrollment
            if val:
                unc = (conf is None or conf < 75.0) or not val.isdigit()
                record.field("farmer_id").set_extracted(
                    val,
                    val,
                    page=page_index,
                    bbox=bbox,
                    method=_method_enum(method),
                    confidence=conf,
                    uncertain=unc,
                )

    return mapped_words


def _extract_farmer_details_grid(
    runner: TesseractRunner,
    page_img: np.ndarray,
    region: Tuple[int, int, int, int],
    page_index: int,
    local_lang: str,
    record: FarmerRecord,
) -> None:
    """Parse the 3-row Farmer Details bordered grid using horizontal/vertical lines."""
    h_img, w_img = page_img.shape[:2]
    grid = detect_table_grid(page_img, region, min_h_ratio=0.65, min_v_ratio=0.80)
    if grid is None or grid.num_rows < 3:
        # Try relaxing vertical line ratio since row 2 has 4 columns while rows 1 & 3 have 2
        grid = detect_table_grid(page_img, region, min_h_ratio=0.65, min_v_ratio=0.15)
    if grid is None or grid.num_rows < 3:
        return

    def _row_col_splits(row_idx: int) -> List[Tuple[int, int, int, int]]:
        ry0, ry1 = grid.y_lines[row_idx], grid.y_lines[row_idx + 1]
        rx0, rx1 = grid.x_lines[0], grid.x_lines[-1]
        # Detect vertical dividers strictly inside this single row band!
        gray = to_gray(page_img[ry0:ry1, rx0:rx1])
        rh, rw = gray.shape[:2]
        _, inv = cv2.threshold(gray, 195, 255, cv2.THRESH_BINARY_INV)
        vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(10, int(rh * 0.65))))
        vm = cv2.morphologyEx(inv, cv2.MORPH_OPEN, vk)
        proj = (vm > 0).sum(axis=0)
        xs = [int(x) for x in range(rw) if proj[x] >= rh * 0.60]
        from farmer_card_studio.ocr.image_ops import cluster_positions

        x_lines = cluster_positions([0] + xs + [rw - 1], tol=10)
        cells = []
        for i in range(len(x_lines) - 1):
            cx0, cx1 = rx0 + x_lines[i], rx0 + x_lines[i + 1]
            if cx1 - cx0 >= 50:
                cells.append((cx0, ry0, cx1, ry1))
        return cells

    def _apply(key: str, rect: Tuple[int, int, int, int], tokens: List[str], *, lang: str = "eng", is_numeric: bool = False, whitelist: Optional[str] = None) -> None:
        res = ocr_labeled_cell_value(
            runner,
            page_img,
            rect,
            tokens,
            value_lang=lang,
            is_numeric=is_numeric,
            whitelist=whitelist,
        )
        bbox = BBox.from_pixel_rect(rect[0], rect[1], rect[2], rect[3], w_img, h_img)
        if res.normalized:
            record.field(key).set_extracted(
                res.raw_text,
                res.normalized,
                page=page_index,
                bbox=bbox,
                method=_method_enum(res.method),
                confidence=res.confidence,
                uncertain=res.uncertain,
            )

    # Row 0: English Name | Local Language Name
    r0_cells = _row_col_splits(0)
    if len(r0_cells) >= 2:
        _apply("farmer_name_en", r0_cells[0], ["Farmer", "Name", "as", "per", "Aadhaar", "in", "English"], lang="eng")
        _apply("farmer_name_local", r0_cells[1], ["Farmer's", "Name", "in", "Local", "Language"], lang=local_lang)

    # Row 1: Gender | Caste Category | Date of Birth | Age
    r1_cells = _row_col_splits(1)
    if len(r1_cells) >= 4:
        _apply("gender", r1_cells[0], ["Gender"], lang="eng")
        _apply("caste_category", r1_cells[1], ["Caste", "Category"], lang="eng")
        _apply("dob", r1_cells[2], ["Date", "of", "Birth"], lang="eng", is_numeric=True, whitelist="0123456789/-.")
        _apply("printed_age", r1_cells[3], ["Age"], lang="eng", is_numeric=True, whitelist="0123456789")

    # Row 2: Identifier Name In English | Identifier Name in Local Language
    r2_cells = _row_col_splits(2)
    if len(r2_cells) >= 2:
        _apply("identifier_name_en", r2_cells[0], ["Identifier", "Name", "In", "English"], lang="eng")
        _apply("identifier_name_local", r2_cells[1], ["Identifier", "Name", "in", "Local", "Language"], lang=local_lang)


def _extract_single_row_pair(
    runner: TesseractRunner,
    page_img: np.ndarray,
    region: Tuple[int, int, int, int],
    page_index: int,
    left_spec: Tuple[str, List[str], str, bool, Optional[str]],
    right_spec: Tuple[str, List[str], str, bool, Optional[str]],
    record: FarmerRecord,
) -> None:
    """Extract a 1-row, 2-column bordered table band."""
    h_img, w_img = page_img.shape[:2]
    rx0, ry0, rx1, ry1 = region
    grid = detect_table_grid(page_img, region, min_h_ratio=0.55, min_v_ratio=0.45)
    if grid is not None and grid.num_rows >= 1 and grid.num_cols >= 2:
        left_rect = grid.cell_rect(0, 0)
        right_rect = grid.cell_rect(0, 1)
    else:
        # Fallback: split near midpoint only inside verified band
        mid = (rx0 + rx1) // 2
        left_rect = (rx0, ry0, mid, ry1)
        right_rect = (mid, ry0, rx1, ry1)

    for (key, tokens, lang, is_num, wl), rect in ((left_spec, left_rect), (right_spec, right_rect)):
        res = ocr_labeled_cell_value(
            runner,
            page_img,
            rect,
            tokens,
            value_lang=lang,
            is_numeric=is_num,
            whitelist=wl,
        )
        bbox = BBox.from_pixel_rect(rect[0], rect[1], rect[2], rect[3], w_img, h_img)
        if res.normalized:
            record.field(key).set_extracted(
                res.raw_text,
                res.normalized,
                page=page_index,
                bbox=bbox,
                method=_method_enum(res.method),
                confidence=res.confidence,
                uncertain=res.uncertain,
            )


def _extract_residence_section(
    runner: TesseractRunner,
    page_img: np.ndarray,
    region: Tuple[int, int, int, int],
    page_index: int,
    local_lang: str,
    record: FarmerRecord,
) -> None:
    """Extract Address (English & Local), Farmer type, and Occupations."""
    # Find the two separate bordered 1-row tables inside the residence vertical span
    rx0, ry0, rx1, ry1 = region
    gray = to_gray(page_img[ry0:ry1, rx0:rx1])
    rh, rw = gray.shape[:2]
    _, inv = cv2.threshold(gray, 195, 255, cv2.THRESH_BINARY_INV)
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(30, int(rw * 0.35)), 1))
    hm = cv2.morphologyEx(inv, cv2.MORPH_OPEN, hk)
    proj = (hm > 0).sum(axis=1)
    from farmer_card_studio.ocr.image_ops import cluster_positions

    ys = cluster_positions([int(y) for y in range(rh) if proj[y] >= rw * 0.55], tol=8)
    # Pair horizontal rules into separate bordered bands (gap > 12 px)
    bands: List[Tuple[int, int]] = []
    if len(ys) >= 4:
        bands.append((ry0 + ys[0], ry0 + ys[1]))
        bands.append((ry0 + ys[2], ry0 + ys[3]))
    elif len(ys) == 3:
        bands.append((ry0 + ys[0], ry0 + ys[1]))
        bands.append((ry0 + ys[1], ry0 + ys[2]))
    else:
        mid = (ry0 + ry1) // 2
        bands.append((ry0, mid))
        bands.append((mid, ry1))

    _extract_single_row_pair(
        runner,
        page_img,
        (rx0, bands[0][0], rx1, bands[0][1]),
        page_index,
        ("address_en", ["Address", "In", "English"], "eng", False, None),
        ("address_local", ["Address", "In", "Local", "Language"], local_lang, False, None),
        record,
    )
    _extract_single_row_pair(
        runner,
        page_img,
        (rx0, bands[1][0], rx1, bands[1][1]),
        page_index,
        ("farmer_type", ["Farmer", "type"], "eng", False, None),
        ("occupations", ["Occupations"], "eng", False, None),
        record,
    )


def _extract_native_text_fallback(
    words: List[NativeWord],
    page_index: int,
    record: FarmerRecord,
) -> bool:
    """Use native PDF text words directly when the document has a usable text layer."""
    if not words:
        return False
    full_text = " ".join(w.text for w in words)
    if "farmer" not in full_text.lower():
        return False

    # Collect lines by rounded y0
    lines_map: Dict[int, List[NativeWord]] = {}
    for wd in words:
        key = int(round(wd.y0 / 6.0))
        lines_map.setdefault(key, []).append(wd)
    lines = []
    for k in sorted(lines_map.keys()):
        lw = sorted(lines_map[k], key=lambda item: item.x0)
        txt = " ".join(w.text for w in lw)
        x0 = min(w.bbox_norm.x0 for w in lw)
        y0 = min(w.bbox_norm.y0 for w in lw)
        x1 = max(w.bbox_norm.x1 for w in lw)
        y1 = max(w.bbox_norm.y1 for w in lw)
        lines.append((txt, BBox(x0, y0, x1, y1)))

    matched_any = False
    for idx, (txt, bbox) in enumerate(lines):
        m_enr = re.search(r"enrollment\s*(?:number|no\.?)?\s*[:\-]?\s*([A-Za-z0-9_\-/]+)", txt, re.I)
        if m_enr:
            record.field("enrollment_number").set_extracted(
                m_enr.group(1), m_enr.group(1), page=page_index, bbox=bbox, method=ExtractionMethod.NATIVE_TEXT
            )
            matched_any = True
        m_fid = re.search(r"farmer\s*id\s*[:\-]?\s*(\d{6,20})", txt, re.I)
        if m_fid:
            record.field("farmer_id").set_extracted(
                m_fid.group(1), m_fid.group(1), page=page_index, bbox=bbox, method=ExtractionMethod.NATIVE_TEXT
            )
            matched_any = True
        m_mob = re.search(r"mobile\s*(?:number|no\.?)?\s*[:\-]?\s*(\d{10})", txt, re.I)
        if m_mob:
            record.field("mobile").set_extracted(
                m_mob.group(1), m_mob.group(1), page=page_index, bbox=bbox, method=ExtractionMethod.NATIVE_TEXT
            )
            matched_any = True
        m_dob = re.search(r"date\s*of\s*birth\s*[:\-]?\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4})", txt, re.I)
        if m_dob:
            record.field("dob").set_extracted(
                m_dob.group(1), m_dob.group(1), page=page_index, bbox=bbox, method=ExtractionMethod.NATIVE_TEXT
            )
            matched_any = True

    if matched_any:
        for txt, bbox in lines:
            record.unmatched_items.append(UnmatchedTextItem(page=page_index, bbox=bbox, text=txt, section="unmatched"))
    return matched_any


class ExtractionPipeline:
    """Sequential, cancellable, privacy-safe PDF extraction pipeline."""

    def __init__(
        self,
        runner: Optional[TesseractRunner] = None,
        temp_mgr: Optional[TempSessionManager] = None,
    ) -> None:
        self.runner = runner or TesseractRunner()
        self.temp_mgr = temp_mgr or TempSessionManager()

    def run(
        self,
        pdf_path: str,
        *,
        local_lang: str = "ben",
        progress_cb: Optional[ProgressCallback] = None,
        is_cancelled: Optional[CancelCheck] = None,
    ) -> ExtractionResult:
        t0 = time.monotonic()
        record = FarmerRecord(local_language=local_lang)
        result = ExtractionResult(record=record)
        preview_dir = self.temp_mgr.create_subdir("pages")

        def _cancelled() -> bool:
            return bool(is_cancelled and is_cancelled())

        def _progress(cur: int, total: int, msg: str) -> None:
            if progress_cb:
                progress_cb(cur, total, msg)

        try:
            pages = inspect_pdf(pdf_path)
        except PdfOpenError as exc:
            result.error_message = f"{exc.message_en}\n{exc.message_bn}"
            return result

        result.pages = pages
        record.source_page_count = len(pages)
        total_pages = len(pages)

        status = self.runner.check_status()
        has_eng = status.available and status.has_lang("eng")
        has_local = status.available and status.has_lang(local_lang)
        if not status.available:
            result.warnings.append(
                "Local Tesseract OCR is not available. Please open Setup Check."
            )
        elif not has_eng:
            result.warnings.append("Tesseract 'eng' language pack is missing.")
        if status.available and not has_local:
            result.warnings.append(
                f"Tesseract '{local_lang}' language pack is missing; local-script fields left blank."
            )
            # Never auto-substitute Hindi for Bengali!
            effective_local = "eng" if local_lang == "eng" else ""
        else:
            effective_local = local_lang

        land_col_map: Optional[Dict[int, str]] = None
        for p_info in pages:
            if _cancelled():
                self.temp_mgr.clear_subdir("pages")
                result.cancelled = True
                return result

            p_idx = p_info.index
            _progress(p_idx + 1, total_pages, f"Rendering page {p_idx + 1}/{total_pages}...")

            try:
                page_bgr = render_pdf_page_bgr(pdf_path, p_idx, dpi=300)
            except Exception as exc:
                result.warnings.append(f"Page {p_idx + 1} could not be rendered ({type(exc).__name__}).")
                continue

            if _cancelled():
                self.temp_mgr.clear_subdir("pages")
                result.cancelled = True
                return result

            # Retain color original for portrait crop before grayscale/deskew adjustments
            color_original = page_bgr.copy()

            # Orientation & deskew correction for scanned pages
            if p_info.is_scanned and status.available:
                osd_rot = self.runner.detect_rotation_osd(page_bgr)
                if osd_rot in (90, 180, 270):
                    page_bgr = rotate_image_90s(page_bgr, osd_rot)
                    color_original = rotate_image_90s(color_original, osd_rot)
                    result.warnings.append(f"Page {p_idx + 1} rotated {osd_rot}° automatically.")
                page_bgr, skew = deskew_image(page_bgr)
                if abs(skew) >= 0.2:
                    color_original, _ = deskew_image(color_original)

            # Save temp preview PNG for the clickable source viewer
            preview_path = preview_dir / f"page_{p_idx + 1}.png"
            save_page_preview_png(color_original, preview_path)
            result.rendered_page_paths.append(str(preview_path))

            # If native text layer is rich & reliable, try native extraction first
            if not p_info.is_scanned and p_idx == 0:
                native_words = extract_native_words(pdf_path, p_idx)
                if _extract_native_text_fallback(native_words, p_idx, record):
                    # Still try portrait extraction
                    photo = extract_portrait_photo(pdf_path, p_idx, color_original)
                    if photo.is_present():
                        record.photo = photo
                    continue

            if not has_eng:
                continue

            h, w = page_bgr.shape[:2]

            if p_idx == 0:
                _progress(1, total_pages, "Detecting sections and extracting page 1...")
                matched, anchors = _verify_page_template(self.runner, page_bgr)
                result.template_matched = matched

                if matched:
                    # Compute section bounding boxes from detected dark header bands
                    x_left = min(b[0] for b in anchors.values())
                    x_right = max(b[2] for b in anchors.values())

                    fd_band = anchors.get("farmer_details")
                    c_band = anchors.get("contact")
                    r_band = anchors.get("residence")
                    l_band = anchors.get("land")

                    top_region_y1 = fd_band[1] - 4 if fd_band else int(_TEMPLATE_HINTS["enrollment_and_id"].y1 * h)
                    enr_region = (
                        x_left,
                        int(h * 0.085),
                        int(w * 0.56),
                        max(int(h * 0.14), top_region_y1),
                    )
                    header_words = _extract_enrollment_and_id(
                        self.runner, page_bgr, enr_region, p_idx, record
                    )

                    # Portrait from right side below "Farmer Photograph"
                    right_hdr_crop = (int(w * 0.72), int(h * 0.085), min(w, x_right + 20), max(int(h * 0.16), top_region_y1))
                    rh_words_raw = self.runner.ocr_words(
                        preprocess_for_ocr(
                            crop_with_white_border(page_bgr, right_hdr_crop, pad_px=0, trim_border=0),
                            scale=1.5,
                            mode="gray",
                        ),
                        lang="eng",
                        psm=6,
                    )
                    rh_words = [
                        OcrWord(
                            text=wd.text,
                            left=right_hdr_crop[0] + int(round(wd.left / 1.5)),
                            top=right_hdr_crop[1] + int(round(wd.top / 1.5)),
                            width=int(round(wd.width / 1.5)),
                            height=int(round(wd.height / 1.5)),
                            conf=wd.conf,
                        )
                        for wd in rh_words_raw
                    ]
                    photo = extract_portrait_photo(
                        pdf_path,
                        p_idx,
                        color_original,
                        header_words=rh_words + header_words,
                        section_top_y=fd_band[1] if fd_band else None,
                        fallback_bbox=_TEMPLATE_HINTS["portrait"],
                    )
                    if photo.is_present():
                        record.photo = photo
                    else:
                        result.warnings.append("Farmer portrait could not be located automatically.")

                    if _cancelled():
                        self.temp_mgr.clear_subdir("pages")
                        result.cancelled = True
                        return result

                    # Farmer Details section
                    if fd_band:
                        fd_y0 = fd_band[3] + 2
                        fd_y1 = (c_band[1] - 4) if c_band else int(_TEMPLATE_HINTS["farmer_details"].y1 * h) + 12
                        _extract_farmer_details_grid(
                            self.runner,
                            page_bgr,
                            (x_left - 4, fd_y0, x_right + 4, fd_y1),
                            p_idx,
                            effective_local or "eng",
                            record,
                        )
                        if not effective_local:
                            record.field("farmer_name_local").value = ""
                            record.field("identifier_name_local").value = ""

                    # Contact section
                    if c_band:
                        c_y0 = c_band[3] + 2
                        c_y1 = (r_band[1] - 4) if r_band else int(_TEMPLATE_HINTS["contact"].y1 * h) + 10
                        _extract_single_row_pair(
                            self.runner,
                            page_bgr,
                            (x_left - 4, c_y0, x_right + 4, c_y1),
                            p_idx,
                            ("mobile", ["Mobile", "Number"], "eng", True, "0123456789+"),
                            ("email", ["Email", "Address"], "eng", False, None),
                            record,
                        )

                    # Residence section
                    if r_band:
                        r_y0 = r_band[3] + 2
                        r_y1 = (l_band[1] - 4) if l_band else int(_TEMPLATE_HINTS["residence"].y1 * h) + 12
                        _extract_residence_section(
                            self.runner,
                            page_bgr,
                            (x_left - 4, r_y0, x_right + 4, r_y1),
                            p_idx,
                            effective_local or "eng",
                            record,
                        )
                        if not effective_local:
                            record.field("address_local").value = ""

                    if _cancelled():
                        self.temp_mgr.clear_subdir("pages")
                        result.cancelled = True
                        return result

                    # Land Ownership Details grid + Totals row
                    if l_band:
                        l_y0 = l_band[3] + 2
                        # Find totals bar below land grid (gap > 10 px after bottom grid rule)
                        land_bottom_search_y1 = int(h * 0.92)
                        # First detect grid tightly inside expected vertical span
                        land_search = (x_left - 4, l_y0, x_right + 4, int(h * 0.855))
                        rows, col_map, grid, land_warns = parse_land_grid(
                            self.runner,
                            page_bgr,
                            land_search,
                            page_index=p_idx,
                            local_lang=effective_local or "eng",
                        )
                        land_col_map = col_map
                        if not effective_local:
                            for row in rows:
                                row.cells["owner_name"].value = ""
                                row.cells["identifier_name_type"].value = ""
                        record.land_rows.extend(rows)
                        result.warnings.extend(land_warns)

                        totals_y0 = (grid.bbox[3] + 4) if grid else int(_TEMPLATE_HINTS["totals"].y0 * h) - 12
                        totals_region = (x_left - 8, totals_y0, x_right + 8, min(h, totals_y0 + int(h * 0.08)))
                        # Verify totals grid exists
                        t_grid = detect_table_grid(page_bgr, totals_region, min_h_ratio=0.55, min_v_ratio=0.40)
                        t_rect = (
                            (t_grid.bbox[0] - 4, t_grid.bbox[1] - 4, t_grid.bbox[2] + 4, t_grid.bbox[3] + 4)
                            if t_grid
                            else (
                                x_left - 4,
                                int(_TEMPLATE_HINTS["totals"].y0 * h) - 6,
                                x_right + 4,
                                int(_TEMPLATE_HINTS["totals"].y1 * h) + 6,
                            )
                        )
                        _extract_single_row_pair(
                            self.runner,
                            page_bgr,
                            t_rect,
                            p_idx,
                            ("total_land_area_ha", ["Total", "Land", "Area", "Owned", "(Hectare)"], "eng", True, "0123456789."),
                            ("num_lands_owned", ["Number", "of", "Lands", "Owned"], "eng", True, "0123456789"),
                            record,
                        )
                else:
                    # Unknown / variant layout: collect OCR text into unmatched viewer for manual mapping
                    result.warnings.append(
                        "Layout did not match the standard Farmer Registration Form template. "
                        "Use Source Viewer to select regions manually."
                    )
                    txt = self.runner.ocr_text(
                        preprocess_for_ocr(page_bgr, scale=1.0, mode="gray"),
                        lang="eng",
                        psm=6,
                    )
                    if txt:
                        record.unmatched_items.append(
                            UnmatchedTextItem(
                                page=p_idx,
                                bbox=BBox(0, 0, 1, 1),
                                text=txt,
                                section="unmatched",
                            )
                        )

            else:
                # Subsequent page: check if it contains continuation land rows OR annexure text
                _progress(p_idx + 1, total_pages, f"Inspecting page {p_idx + 1} (annexure / continuation)...")
                cont_grid = detect_table_grid(page_bgr, (0, 0, w, h), min_h_ratio=0.55, min_v_ratio=0.45)
                if cont_grid is not None and cont_grid.num_cols >= 10:
                    cont_rows, col_map, _, c_warns = parse_land_grid(
                        self.runner,
                        page_bgr,
                        cont_grid.bbox,
                        page_index=p_idx,
                        local_lang=effective_local or "eng",
                        skip_header=False,
                        known_col_map=land_col_map,
                    )
                    if col_map:
                        land_col_map = col_map
                    record.land_rows.extend(cont_rows)
                    result.warnings.extend(c_warns)

                annex = parse_annexure_page(self.runner, page_bgr)
                if annex.full_text:
                    if record.annexure_text:
                        record.annexure_text += "\n\n" + annex.full_text
                    else:
                        record.annexure_text = annex.full_text
                    record.unmatched_items.append(
                        UnmatchedTextItem(
                            page=p_idx,
                            bbox=BBox(0, 0, 1, 1),
                            text=annex.full_text,
                            section="annexure",
                        )
                    )
                if annex.date_value and not record.get("annexure_date"):
                    record.field("annexure_date").set_extracted(
                        annex.date_value,
                        annex.date_value,
                        page=p_idx,
                        bbox=annex.date_bbox,
                        method=ExtractionMethod.OCR_ENG,
                        confidence=annex.date_conf,
                        uncertain=annex.date_conf is None or annex.date_conf < 72.0,
                    )
                if annex.farmer_name and not record.get("annexure_farmer_name"):
                    record.field("annexure_farmer_name").set_extracted(
                        annex.farmer_name,
                        annex.farmer_name,
                        page=p_idx,
                        bbox=annex.name_bbox,
                        method=ExtractionMethod.OCR_ENG,
                        confidence=annex.name_conf,
                        uncertain=annex.name_conf is None or annex.name_conf < 70.0,
                    )

        result.elapsed_sec = time.monotonic() - t0
        _log.info(
            "Extraction completed: pages=%d, rows=%d, template=%s, elapsed=%.2fs",
            total_pages,
            len(record.land_rows),
            result.template_matched,
            result.elapsed_sec,
        )
        return result
