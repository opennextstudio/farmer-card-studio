"""Farmer portrait extraction preserving color and face proportions."""

from __future__ import annotations

import io
from typing import Optional, Tuple

import cv2
import numpy as np
from PIL import Image

from farmer_card_studio.models import BBox, PhotoData
from farmer_card_studio.ocr.pdf_inspect import find_embedded_portrait_candidate
from farmer_card_studio.ocr.tesseract_runner import OcrWord


def _crop_to_png_bytes(img_bgr: np.ndarray) -> bytes:
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG")
    return buf.getvalue()


def _is_non_blank_portrait(crop_bgr: np.ndarray) -> bool:
    if crop_bgr is None or crop_bgr.size == 0:
        return False
    h, w = crop_bgr.shape[:2]
    if w < 28 or h < 28:
        return False
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    # Real photo has noticeable variance (not blank white or solid black)
    std = float(np.std(gray))
    mean = float(np.mean(gray))
    return std >= 12.0 and 15.0 <= mean <= 248.0


def _tighten_white_margins(crop_bgr: np.ndarray, pad_px: int = 2) -> np.ndarray:
    """Trim pure-white outer borders around the portrait without cutting head/chin."""
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    mask = gray < 248
    if not mask.any():
        return crop_bgr
    ys, xs = np.where(mask)
    h, w = crop_bgr.shape[:2]
    y0 = max(0, int(ys.min()) - pad_px)
    y1 = min(h, int(ys.max()) + pad_px + 1)
    x0 = max(0, int(xs.min()) - pad_px)
    x1 = min(w, int(xs.max()) + pad_px + 1)
    if (y1 - y0) < h * 0.45 or (x1 - x0) < w * 0.45:
        return crop_bgr
    return crop_bgr[y0:y1, x0:x1]


def extract_portrait_photo(
    pdf_path: str,
    page_index: int,
    page_color_bgr: np.ndarray,
    *,
    header_words: Optional[list[OcrWord]] = None,
    section_top_y: Optional[int] = None,
    fallback_bbox: Optional[BBox] = None,
) -> PhotoData:
    """Extract the real portrait from embedded image or color page crop.

    Excludes the 'Farmer Photograph' heading above the image.
    """
    # 1. Try embedded image when the PDF is not a single flattened scan
    emb = find_embedded_portrait_candidate(pdf_path, page_index, anchor_bbox=fallback_bbox)
    if emb is not None:
        png_bytes, bbox = emb
        return PhotoData(image_bytes=png_bytes, source="embedded", page=page_index, bbox=bbox)

    h, w = page_color_bgr.shape[:2]
    crop_rect: Optional[Tuple[int, int, int, int]] = None

    # 2. Anchor below "Farmer Photograph" words if detected
    if header_words:
        photo_words = [
            hw for hw in header_words if "photograph" in hw.text.lower() or "photo" in hw.text.lower()
        ]
        if photo_words:
            # Find matching 'Farmer' word near it on the same horizontal band
            pw = max(photo_words, key=lambda x: x.right)
            same_line = [
                hw
                for hw in header_words
                if abs(hw.top - pw.top) <= max(20, pw.height)
                and hw.left >= pw.left - int(w * 0.08)
                and hw.right <= pw.right + 20
            ]
            label_left = min(hw.left for hw in same_line)
            label_right = max(hw.right for hw in same_line)
            label_bottom = max(hw.bottom for hw in same_line)

            y0 = min(h - 1, label_bottom + 6)
            y1 = (section_top_y - 4) if (section_top_y and section_top_y > y0 + 30) else int(h * 0.25)
            # Search for actual photo ink bounds inside column beneath label
            x_search0 = max(0, label_left - int(w * 0.02))
            x_search1 = min(w, label_right + int(w * 0.02))
            search = page_color_bgr[y0:y1, x_search0:x_search1]
            if search.size > 0:
                gray = cv2.cvtColor(search, cv2.COLOR_BGR2GRAY)
                non_white = gray < 245
                if non_white.any():
                    ys, xs = np.where(non_white)
                    crop_rect = (
                        x_search0 + int(xs.min()),
                        y0 + int(ys.min()),
                        x_search0 + int(xs.max()) + 1,
                        y0 + int(ys.max()) + 1,
                    )

    # 3. Fallback template hint (only after caller verified matching template)
    if crop_rect is None and fallback_bbox is not None:
        x0, y0, x1, y1 = fallback_bbox.to_pixel_rect(w, h)
        # Slightly expand search around hint to avoid clipping head/chin/ears
        pad_x = int(w * 0.008)
        pad_y = int(h * 0.008)
        sx0 = max(0, x0 - pad_x)
        sy0 = max(0, y0 - pad_y)
        sx1 = min(w, x1 + pad_x)
        sy1 = min(h, y1 + pad_y)
        sub = page_color_bgr[sy0:sy1, sx0:sx1]
        if sub.size > 0:
            sub = _tighten_white_margins(sub, pad_px=2)
            # Use original search rect if tightening failed
            crop_rect = (sx0, sy0, sx1, sy1)

    if crop_rect is None:
        return PhotoData()

    cx0, cy0, cx1, cy1 = crop_rect
    cx0, cy0 = max(0, cx0), max(0, cy0)
    cx1, cy1 = min(w, cx1), min(h, cy1)
    if cx1 - cx0 < 20 or cy1 - cy0 < 20:
        return PhotoData()

    crop = _tighten_white_margins(page_color_bgr[cy0:cy1, cx0:cx1], pad_px=2)
    if not _is_non_blank_portrait(crop):
        return PhotoData()

    return PhotoData(
        image_bytes=_crop_to_png_bytes(crop),
        source="crop",
        page=page_index,
        bbox=BBox.from_pixel_rect(cx0, cy0, cx1, cy1, w, h),
    )
