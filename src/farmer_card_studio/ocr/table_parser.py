"""Land ownership 12-column grid parser with wrap repair and decimal-pair splitting."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from farmer_card_studio.models import BBox, ExtractionMethod, FieldValue, LandRow
from farmer_card_studio.ocr.image_ops import (
    DetectedGrid,
    crop_with_white_border,
    detect_table_grid,
    preprocess_for_ocr,
    remove_grid_lines,
)
from farmer_card_studio.ocr.region_ocr import (
    clean_whitespace,
    ocr_asterisk_or_symbol_cell,
    ocr_numeric_crop,
)
from farmer_card_studio.ocr.tesseract_runner import TesseractRunner

# Recombination rules ONLY for known broken-mid-word wraps in narrow cells.
# Preserves multi-word names like "WEST BENGAL" and "Madhya Shalbari (D)".
_BROKEN_WORD_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bJALPAIG\s+URI\b", re.IGNORECASE), "JALPAIGURI"),
    (re.compile(r"\bBANARH\s+AT\b", re.IGNORECASE), "BANARHAT"),
    (re.compile(r"\bSHALBAR\s+I\b", re.IGNORECASE), "SHALBARI"),
    (re.compile(r"\bBENG\s+AL\b", re.IGNORECASE), "BENGAL"),
    (re.compile(r"\bDARJEEL\s+ING\b", re.IGNORECASE), "DARJEELING"),
    (re.compile(r"\bCOOCHBE\s+HAR\b", re.IGNORECASE), "COOCHBEHAR"),
    (re.compile(r"\bALIPURD\s+UAR\b", re.IGNORECASE), "ALIPURDUAR"),
    (re.compile(r"\bKALIMPO\s+NG\b", re.IGNORECASE), "KALIMPONG"),
    (re.compile(r"\bMALB\s+AZAR\b", re.IGNORECASE), "MALBAZAR"),
    (re.compile(r"\bDHUPGU\s+RI\b", re.IGNORECASE), "DHUPGURI"),
    (re.compile(r"\bMAINAG\s+URI\b", re.IGNORECASE), "MAINAGURI"),
    (re.compile(r"\bNAGRAK\s+ATA\b", re.IGNORECASE), "NAGRAKATA"),
)

_AREA_NUM_RE = re.compile(r"\d+(?:\.\d+)?")

EXPECTED_HEADERS: Tuple[str, ...] = (
    "state",
    "district",
    "sub_district",
    "village",
    "survey_no",
    "sub_survey_no",
    "owner_name",
    "identifier_name_type",
    "owner_type",
    "owner_share_type",
    "extent_total",
    "extent_assigned",
)


def recombine_wrapped_text(raw: str) -> str:
    """Rejoin line-wrapped cell text while preserving genuine word spaces and (D)."""
    text = clean_whitespace(raw)
    if not text:
        return ""
    for pat, repl in _BROKEN_WORD_PATTERNS:
        text = pat.sub(repl, text)
    # Remove accidental spaces inside parentheses like "( D )" -> "(D)"
    text = re.sub(r"\(\s*([A-Za-z0-9])\s*\)", r"(\1)", text)
    return text.strip()


def split_area_pair(raw: str) -> Tuple[str, str]:
    """Split '0.153781, 0.380001,' into ('0.153781', '0.380001') preserving raw digits."""
    if not raw:
        return "", ""
    # Replace newlines and stray trailing commas, keep decimal points intact
    cleaned = raw.replace("\n", " ").replace(";", ",").replace(" ", "")
    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    if len(parts) >= 2:
        ha = _clean_single_area(parts[0])
        acre = _clean_single_area(parts[1])
        return ha, acre
    nums = _AREA_NUM_RE.findall(raw)
    if len(nums) >= 2:
        return nums[0], nums[1]
    if len(nums) == 1:
        return nums[0], ""
    return raw.strip().strip(","), ""


def _clean_single_area(part: str) -> str:
    s = part.strip().strip(",")
    m = _AREA_NUM_RE.search(s)
    # Preserve raw if it looks like a pure decimal, else keep raw for operator review
    if m and m.group(0) == s:
        return s
    return s


def _map_header_columns(headers: List[str]) -> Dict[int, str]:
    """Map column index -> canonical role using header text verification."""
    mapping: Dict[int, str] = {}
    for col_idx, raw in enumerate(headers):
        h = re.sub(r"[^a-z0-9]+", " ", raw.lower()).strip()
        if "state" in h:
            mapping[col_idx] = "state"
        elif "sub" in h and "dist" in h:
            mapping[col_idx] = "sub_district"
        elif "district" in h or h == "dist":
            mapping[col_idx] = "district"
        elif "village" in h or "vill" in h:
            mapping[col_idx] = "village"
        elif "s/s" in raw.lower() or ("s" in h.split() and "s" in h.split() and h.count("s") >= 2):
            mapping[col_idx] = "sub_survey_no"
        elif "s no" in h or "survey" in h or h == "s":
            mapping[col_idx] = "survey_no"
        elif "identifier" in h:
            mapping[col_idx] = "identifier_name_type"
        elif "owner" in h and "share" in h:
            mapping[col_idx] = "owner_share_type"
        elif "owner" in h and "type" in h:
            mapping[col_idx] = "owner_type"
        elif "owner" in h and "name" in h:
            mapping[col_idx] = "owner_name"
        elif "total" in h and "area" in h:
            mapping[col_idx] = "extent_total"
        elif "assigned" in h:
            mapping[col_idx] = "extent_assigned"

    # Fallback positional mapping strictly when grid has exact 12 columns
    if len(headers) == 12 and len(mapping) >= 6:
        for i, role in enumerate(EXPECTED_HEADERS):
            mapping.setdefault(i, role)
    elif len(headers) == 12 and not mapping:
        mapping = {i: role for i, role in enumerate(EXPECTED_HEADERS)}
    return mapping


def _ocr_cell_lines(
    runner: TesseractRunner,
    page_img: np.ndarray,
    rect: Tuple[int, int, int, int],
    *,
    lang: str = "eng",
    psm: int = 6,
    scale: float = 2.0,
) -> Tuple[str, Optional[float]]:
    crop = crop_with_white_border(page_img, rect, pad_px=0, trim_border=3)
    cleaned = remove_grid_lines(crop)
    padded = cv2.copyMakeBorder(cleaned, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255)
    # Blank ink check
    _, inv = cv2.threshold(cleaned, 200, 255, cv2.THRESH_BINARY_INV)
    if int((inv > 0).sum()) < 10:
        return "", None
    prep = preprocess_for_ocr(padded, scale=scale, mode="gray")
    txt, conf, _ = runner.ocr_text_and_conf(prep, lang=lang, psm=psm)
    if not txt.strip():
        prep = preprocess_for_ocr(padded, scale=scale + 0.5, mode="otsu")
        txt, conf, _ = runner.ocr_text_and_conf(prep, lang=lang, psm=psm)
    return txt.strip(), conf


def _ocr_area_cell(
    runner: TesseractRunner,
    page_img: np.ndarray,
    rect: Tuple[int, int, int, int],
) -> Tuple[str, str, str, Optional[float], bool]:
    """Read an area pair cell '(Hectare, Acre,)' with high-res numeric retries."""
    crop = crop_with_white_border(page_img, rect, pad_px=0, trim_border=3)
    cleaned = remove_grid_lines(crop)
    padded = cv2.copyMakeBorder(cleaned, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=255)
    _, inv = cv2.threshold(cleaned, 200, 255, cv2.THRESH_BINARY_INV)
    if int((inv > 0).sum()) < 12:
        return "", "", "", None, False

    best_raw = ""
    best_conf: Optional[float] = None
    for scale, mode, psm in ((2.5, "gray", 6), (3.0, "otsu", 6), (3.0, "adaptive", 6)):
        prep = preprocess_for_ocr(padded, scale=scale, mode=mode)
        txt, conf, _ = runner.ocr_text_and_conf(
            prep, lang="eng", psm=psm, whitelist="0123456789.,"
        )
        txt = txt.strip()
        if not txt:
            continue
        ha_try, acre_try = split_area_pair(txt)
        score = (conf or 0.0) + (15.0 if ha_try and acre_try else 0.0)
        best_score = (best_conf or -1.0) + (
            15.0 if all(split_area_pair(best_raw)) and best_raw else 0.0
        )
        if score > best_score:
            best_raw = txt
            best_conf = conf
        if ha_try and acre_try and conf is not None and conf >= 88.0:
            break

    ha, acre = split_area_pair(best_raw)
    uncertain = (not ha or not acre) or (best_conf is None or best_conf < 72.0)
    # Check both values look like clean decimals (never silently guess ambiguous digits)
    if ha and not re.match(r"^\d+(?:\.\d+)?$", ha):
        uncertain = True
    if acre and not re.match(r"^\d+(?:\.\d+)?$", acre):
        uncertain = True
    return best_raw, ha, acre, best_conf, uncertain


def parse_land_grid(
    runner: TesseractRunner,
    page_img: np.ndarray,
    region: Tuple[int, int, int, int],
    *,
    page_index: int = 0,
    local_lang: str = "ben",
    skip_header: bool = False,
    known_col_map: Optional[Dict[int, str]] = None,
) -> Tuple[List[LandRow], Optional[Dict[int, str]], Optional[DetectedGrid], List[str]]:
    """Detect grid, verify headers, and extract all land rows in exact source order."""
    warnings: List[str] = []
    grid = detect_table_grid(page_img, region, min_h_ratio=0.55, min_v_ratio=0.45)
    if grid is None or grid.num_rows < 1 or grid.num_cols < 2:
        warnings.append("Land ownership table grid could not be detected reliably.")
        return [], None, grid, warnings

    h_img, w_img = page_img.shape[:2]
    start_row = 0
    col_map: Dict[int, str] = {}

    if not skip_header and grid.num_rows >= 2:
        headers: List[str] = []
        for c in range(grid.num_cols):
            raw_h, _ = _ocr_cell_lines(
                runner, page_img, grid.cell_rect(0, c), lang="eng", psm=6, scale=1.8
            )
            headers.append(clean_whitespace(raw_h))
        col_map = _map_header_columns(headers)
        if col_map:
            start_row = 1
        elif known_col_map:
            col_map = dict(known_col_map)
    elif known_col_map:
        col_map = dict(known_col_map)

    if not col_map:
        warnings.append("Land table column headers could not be mapped automatically.")
        return [], None, grid, warnings

    rows: List[LandRow] = []
    for r in range(start_row, grid.num_rows):
        land_row = LandRow()
        for c in range(grid.num_cols):
            role = col_map.get(c)
            if not role:
                continue
            rect = grid.cell_rect(r, c)
            bbox = BBox.from_pixel_rect(rect[0], rect[1], rect[2], rect[3], w_img, h_img)

            if role == "sub_survey_no":
                crop = crop_with_white_border(page_img, rect, pad_px=0, trim_border=3)
                res = ocr_asterisk_or_symbol_cell(runner, crop)
                fv = FieldValue()
                fv.set_extracted(
                    res.raw_text,
                    res.normalized,
                    page=page_index,
                    bbox=bbox,
                    method=ExtractionMethod.OCR_NUMERIC_RETRY,
                    confidence=res.confidence,
                    uncertain=res.uncertain,
                )
                land_row.cells["sub_survey_no"] = fv

            elif role == "survey_no":
                crop = crop_with_white_border(page_img, rect, pad_px=0, trim_border=3)
                cleaned = remove_grid_lines(crop)
                padded = cv2.copyMakeBorder(cleaned, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255)
                res = ocr_numeric_crop(runner, padded, whitelist="0123456789/-_.*A-Za-z")
                fv = FieldValue()
                fv.set_extracted(
                    res.raw_text,
                    res.normalized,
                    page=page_index,
                    bbox=bbox,
                    method=ExtractionMethod.OCR_NUMERIC_RETRY,
                    confidence=res.confidence,
                    uncertain=res.uncertain,
                )
                land_row.cells["survey_no"] = fv

            elif role in ("owner_name", "identifier_name_type"):
                # Dedicated local-script OCR for Bengali/Devanagari names
                raw_txt, conf = _ocr_cell_lines(
                    runner, page_img, rect, lang=local_lang, psm=6, scale=2.2
                )
                norm = clean_whitespace(raw_txt)
                fv = FieldValue()
                method = ExtractionMethod.OCR_BEN if local_lang == "ben" else ExtractionMethod.OCR_HIN
                fv.set_extracted(
                    raw_txt,
                    norm,
                    page=page_index,
                    bbox=bbox,
                    method=method,
                    confidence=conf,
                    uncertain=bool(norm) and (conf is None or conf < 62.0),
                )
                land_row.cells[role] = fv

            elif role in ("extent_total", "extent_assigned"):
                raw_txt, ha, acre, conf, unc = _ocr_area_cell(runner, page_img, rect)
                ha_key = "total_area_ha" if role == "extent_total" else "assigned_area_ha"
                acre_key = "total_area_acre" if role == "extent_total" else "assigned_area_acre"
                fv_ha = FieldValue()
                fv_ha.set_extracted(
                    raw_txt,
                    ha,
                    page=page_index,
                    bbox=bbox,
                    method=ExtractionMethod.OCR_NUMERIC_RETRY,
                    confidence=conf,
                    uncertain=unc,
                )
                fv_ac = FieldValue()
                fv_ac.set_extracted(
                    raw_txt,
                    acre,
                    page=page_index,
                    bbox=bbox,
                    method=ExtractionMethod.OCR_NUMERIC_RETRY,
                    confidence=conf,
                    uncertain=unc,
                )
                land_row.cells[ha_key] = fv_ha
                land_row.cells[acre_key] = fv_ac

            else:
                raw_txt, conf = _ocr_cell_lines(
                    runner, page_img, rect, lang="eng", psm=6, scale=2.0
                )
                norm = recombine_wrapped_text(raw_txt)
                fv = FieldValue()
                fv.set_extracted(
                    raw_txt,
                    norm,
                    page=page_index,
                    bbox=bbox,
                    method=ExtractionMethod.OCR_ENG,
                    confidence=conf,
                    uncertain=bool(norm) and (conf is None or conf < 68.0),
                )
                land_row.cells[role] = fv

        if not land_row.is_completely_blank():
            rows.append(land_row)

    return rows, col_map, grid, warnings
