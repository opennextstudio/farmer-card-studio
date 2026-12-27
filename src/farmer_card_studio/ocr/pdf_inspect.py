"""PDF inspection, safe opening, sequential 300 DPI rendering, and embedded image access."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
import pdfplumber
import pypdfium2 as pdfium
from PIL import Image

from farmer_card_studio.logging_utils import get_logger
from farmer_card_studio.models import BBox, PageInfo

_log = get_logger("ocr.pdf")

MAX_RENDER_SIDE_PX = 4800  # guard against extreme memory spikes on huge pages


class PdfOpenError(RuntimeError):
    """Raised when a PDF is invalid, password-protected, or unsupported."""

    def __init__(self, code: str, message_en: str, message_bn: str) -> None:
        super().__init__(message_en)
        self.code = code
        self.message_en = message_en
        self.message_bn = message_bn


@dataclass
class NativeWord:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    page_w: float
    page_h: float

    @property
    def bbox_norm(self) -> BBox:
        if self.page_w <= 0 or self.page_h <= 0:
            return BBox(0, 0, 0, 0)
        return BBox(
            self.x0 / self.page_w,
            self.y0 / self.page_h,
            self.x1 / self.page_w,
            self.y1 / self.page_h,
        ).clamp()


def inspect_pdf(pdf_path: str) -> List[PageInfo]:
    """Inspect each page's dimensions, native text count, and embedded images."""
    path = Path(pdf_path)
    if not path.is_file():
        raise PdfOpenError(
            "FILE_NOT_FOUND",
            "Selected PDF file could not be found.",
            "নির্বাচিত PDF ফাইলটি পাওয়া যায়নি।",
        )
    if path.stat().st_size == 0:
        raise PdfOpenError(
            "EMPTY_FILE",
            "Selected PDF file is empty.",
            "নির্বাচিত PDF ফাইলটি খালি।",
        )

    # First verify PDFium can open it cleanly (detects password / corruption)
    try:
        doc = pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as exc:
        msg = str(exc).lower()
        if "password" in msg:
            raise PdfOpenError(
                "LOCKED_PDF",
                "This PDF is password-protected. Please unlock it locally before opening.",
                "এই PDF-এ পাসওয়ার্ড দেওয়া আছে। অনুগ্রহ করে আগে পাসওয়ার্ড খুলে নিন।",
            ) from exc
        raise PdfOpenError(
            "INVALID_PDF",
            "Could not open this PDF. It may be corrupted or unsupported.",
            "এই PDF খোলা যায়নি। ফাইলটি নষ্ট বা অসমর্থিত হতে পারে।",
        ) from exc
    except Exception as exc:
        raise PdfOpenError(
            "INVALID_PDF",
            f"Could not open PDF ({type(exc).__name__}).",
            "PDF ফাইলটি খোলা যায়নি।",
        ) from exc

    page_count = len(doc)
    doc.close()
    if page_count == 0:
        raise PdfOpenError(
            "NO_PAGES",
            "This PDF contains zero pages.",
            "এই PDF-এ কোনো পৃষ্ঠা নেই।",
        )

    infos: List[PageInfo] = []
    try:
        with pdfplumber.open(str(path)) as pdf:
            for idx, page in enumerate(pdf.pages):
                w = float(page.width or 0)
                h = float(page.height or 0)
                text = (page.extract_text() or "").strip()
                char_count = len(text)
                img_count = len(page.images or [])
                rot = int(getattr(page, "rotation", 0) or 0)
                # Consider scanned if fewer than 60 usable characters
                is_scanned = char_count < 60
                infos.append(
                    PageInfo(
                        index=idx,
                        width_pt=w,
                        height_pt=h,
                        is_landscape=w >= h,
                        native_char_count=char_count,
                        embedded_image_count=img_count,
                        rotation_deg=rot,
                        is_scanned=is_scanned,
                    )
                )
    except Exception as exc:
        _log.warning("pdfplumber inspection warning: %s", type(exc).__name__)
        # Fallback to PDFium metadata only
        doc = pdfium.PdfDocument(str(path))
        try:
            for idx in range(len(doc)):
                p = doc[idx]
                w, h = p.get_size()
                infos.append(
                    PageInfo(
                        index=idx,
                        width_pt=float(w),
                        height_pt=float(h),
                        is_landscape=w >= h,
                        native_char_count=0,
                        embedded_image_count=0,
                        rotation_deg=int(p.get_rotation() or 0),
                        is_scanned=True,
                    )
                )
        finally:
            doc.close()

    return infos


def render_pdf_page_bgr(
    pdf_path: str,
    page_index: int,
    *,
    dpi: int = 300,
) -> np.ndarray:
    """Render one PDF page to a BGR numpy image in color (sequential-safe)."""
    doc = pdfium.PdfDocument(pdf_path)
    try:
        if page_index < 0 or page_index >= len(doc):
            raise IndexError(f"Page index out of range: {page_index}")
        page = doc[page_index]
        w_pt, h_pt = page.get_size()
        scale = dpi / 72.0
        max_pt = max(w_pt, h_pt, 1.0)
        if max_pt * scale > MAX_RENDER_SIDE_PX:
            scale = MAX_RENDER_SIDE_PX / max_pt
        bitmap = page.render(scale=scale)
        pil_img = bitmap.to_pil().convert("RGB")
        arr = np.array(pil_img)
        return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
    finally:
        doc.close()


def extract_native_words(pdf_path: str, page_index: int) -> List[NativeWord]:
    """Extract positioned native words if the PDF page has a text layer."""
    words: List[NativeWord] = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            if page_index >= len(pdf.pages):
                return []
            page = pdf.pages[page_index]
            pw, ph = float(page.width), float(page.height)
            for item in page.extract_words(keep_blank_chars=False, use_text_flow=False) or []:
                words.append(
                    NativeWord(
                        text=str(item.get("text", "")),
                        x0=float(item.get("x0", 0)),
                        y0=float(item.get("top", 0)),
                        x1=float(item.get("x1", 0)),
                        y1=float(item.get("bottom", 0)),
                        page_w=pw,
                        page_h=ph,
                    )
                )
    except Exception as exc:
        _log.warning("Native word extraction failed on p%d: %s", page_index, type(exc).__name__)
    return words


def find_embedded_portrait_candidate(
    pdf_path: str,
    page_index: int,
    anchor_bbox: Optional[BBox] = None,
) -> Optional[Tuple[bytes, BBox]]:
    """If the PDF has multiple embedded images (not a single flattened scan), extract portrait."""
    try:
        with pdfplumber.open(pdf_path) as pdf:
            if page_index >= len(pdf.pages):
                return None
            page = pdf.pages[page_index]
            imgs = page.images or []
            if len(imgs) <= 1:
                # Single flattened scan image; use page crop extractor instead
                return None
            pw, ph = float(page.width), float(page.height)
            candidates = []
            for img in imgs:
                ix0 = float(img.get("x0", 0)) / pw
                iy0 = float(img.get("top", 0)) / ph
                ix1 = float(img.get("x1", 0)) / pw
                iy1 = float(img.get("bottom", 0)) / ph
                iw = ix1 - ix0
                ih = iy1 - iy0
                # Portrait is small-to-medium, roughly square/vertical in upper right
                if not (0.02 <= iw <= 0.25 and 0.04 <= ih <= 0.35):
                    continue
                if anchor_bbox is not None:
                    cx, cy = (ix0 + ix1) / 2, (iy0 + iy1) / 2
                    ax, ay = (anchor_bbox.x0 + anchor_bbox.x1) / 2, (anchor_bbox.y0 + anchor_bbox.y1) / 2
                    dist = ((cx - ax) ** 2 + (cy - ay) ** 2) ** 0.5
                    if dist > 0.22:
                        continue
                candidates.append((ix0, iy0, ix1, iy1))
            if not candidates:
                return None
            # Prefer upper-rightmost candidate
            candidates.sort(key=lambda b: (-b[0], b[1]))
            bx0, by0, bx1, by1 = candidates[0]
            # Render the crop cleanly at 400 DPI to preserve portrait quality
            doc = pdfium.PdfDocument(pdf_path)
            try:
                p = doc[page_index]
                pil = p.render(scale=400 / 72.0).to_pil().convert("RGB")
                W, H = pil.size
                crop = pil.crop(
                    (int(bx0 * W), int(by0 * H), int(bx1 * W), int(by1 * H))
                )
                import io

                buf = io.BytesIO()
                crop.save(buf, format="PNG")
                return buf.getvalue(), BBox(bx0, by0, bx1, by1).clamp()
            finally:
                doc.close()
    except Exception:
        return None


def save_page_preview_png(img_bgr: np.ndarray, out_path: Path, max_side: int = 2200) -> str:
    """Save a moderately sized color preview PNG to temp storage for source viewing."""
    h, w = img_bgr.shape[:2]
    scale = min(1.0, max_side / max(w, h, 1))
    if scale < 1.0:
        resized = cv2.resize(img_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    else:
        resized = img_bgr
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
    Image.fromarray(rgb).save(str(out_path), format="PNG")
    return str(out_path)
