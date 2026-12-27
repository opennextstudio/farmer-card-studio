"""Page 2 annexure consent viewer text, Date, and repeated Farmer Name cross-check parser."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

import numpy as np

from farmer_card_studio.models import BBox
from farmer_card_studio.ocr.image_ops import preprocess_for_ocr
from farmer_card_studio.ocr.tesseract_runner import OcrWord, TesseractRunner

_DATE_RE = re.compile(r"\b(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4})\b")


@dataclass
class AnnexureData:
    full_text: str = ""
    date_value: str = ""
    date_bbox: Optional[BBox] = None
    date_conf: Optional[float] = None
    farmer_name: str = ""
    name_bbox: Optional[BBox] = None
    name_conf: Optional[float] = None


def parse_annexure_page(
    runner: TesseractRunner,
    page_img: np.ndarray,
) -> AnnexureData:
    """Extract annexure text, Date, and repeated Farmer Name without affecting DOB."""
    h, w = page_img.shape[:2]
    data = AnnexureData()
    prep = preprocess_for_ocr(page_img, scale=1.0, mode="gray")
    words = runner.ocr_words(prep, lang="eng", psm=6)
    if not words:
        return data

    # Group into lines preserving vertical order
    lines_map: dict = {}
    for wd in words:
        lines_map.setdefault((wd.block_num, wd.par_num, wd.line_num), []).append(wd)

    sorted_lines = []
    for key in sorted(lines_map.keys()):
        lw = sorted(lines_map[key], key=lambda item: item.left)
        text = " ".join(item.text for item in lw).strip()
        if text:
            sorted_lines.append((text, lw))
    data.full_text = "\n".join(t for t, _ in sorted_lines)

    # 1. Extract Date: DD/MM/YYYY near "Date"
    for text, lw in sorted_lines:
        if "date" in text.lower():
            m = _DATE_RE.search(text)
            if m:
                data.date_value = m.group(1)
                date_words = [x for x in lw if m.group(1) in x.text or _DATE_RE.search(x.text)]
                target = date_words if date_words else lw
                x0 = min(x.left for x in target)
                y0 = min(x.top for x in target)
                x1 = max(x.right for x in target)
                y1 = max(x.bottom for x in target)
                data.date_bbox = BBox.from_pixel_rect(x0, y0, x1, y1, w, h)
                confs = [x.conf for x in target if x.conf >= 0]
                data.date_conf = (sum(confs) / len(confs)) if confs else None
                break

    if not data.date_value:
        for text, lw in sorted_lines:
            m = _DATE_RE.search(text)
            if m:
                data.date_value = m.group(1)
                x0 = min(x.left for x in lw)
                y0 = min(x.top for x in lw)
                x1 = max(x.right for x in lw)
                y1 = max(x.bottom for x in lw)
                data.date_bbox = BBox.from_pixel_rect(x0, y0, x1, y1, w, h)
                confs = [x.conf for x in lw if x.conf >= 0]
                data.date_conf = (sum(confs) / len(confs)) if confs else None
                break

    # 2. Extract Farmer Name directly below "Farmer Name" heading (usually right side)
    farmer_name_anchors = []
    for text, lw in sorted_lines:
        if re.fullmatch(r"farmer\s+name:?", text.strip(), re.IGNORECASE) and lw[0].left > w * 0.45:
            farmer_name_anchors.append(lw)
    if not farmer_name_anchors:
        for i, wd in enumerate(words):
            if wd.text.lower().strip(":") == "farmer" and wd.left > w * 0.45:
                near_name = [
                    w2 for w2 in words
                    if w2.text.lower().strip(":") == "name"
                    and abs(w2.top - wd.top) <= max(16, wd.height)
                    and 0 < w2.left - wd.right <= 80
                ]
                if near_name:
                    farmer_name_anchors.append([wd, near_name[0]])

    if farmer_name_anchors:
        anchor_line = sorted(farmer_name_anchors, key=lambda ln: ln[0].top)[-1]
        anchor_left = min(wd.left for wd in anchor_line)
        label_bottom = max(wd.bottom for wd in anchor_line)
        anchor_h = max(wd.height for wd in anchor_line)
        # Find words on same right column just below label
        below_words = [
            wd
            for wd in words
            if wd.left >= anchor_left - int(w * 0.08)
            and wd.top > label_bottom + 4
            and wd.top <= label_bottom + int(h * 0.10)
            and wd.text.lower() not in ("farmer", "name")
        ]
        if below_words:
            # Take nearest single line below label
            first_y = min(wd.top for wd in below_words)
            line_words = sorted(
                [wd for wd in below_words if abs(wd.top - first_y) <= max(20, anchor_h)],
                key=lambda item: item.left,
            )
            data.farmer_name = " ".join(wd.text for wd in line_words).strip()
            x0 = min(wd.left for wd in line_words)
            y0 = min(wd.top for wd in line_words)
            x1 = max(wd.right for wd in line_words)
            y1 = max(wd.bottom for wd in line_words)
            data.name_bbox = BBox.from_pixel_rect(x0, y0, x1, y1, w, h)
            confs = [wd.conf for wd in line_words if wd.conf >= 0]
            data.name_conf = (sum(confs) / len(confs)) if confs else None

    return data
