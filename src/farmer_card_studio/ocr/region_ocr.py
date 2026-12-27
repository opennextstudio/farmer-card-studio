"""Region-level OCR helpers separating English labels from local-script values."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np

from farmer_card_studio.ocr.image_ops import (
    crop_with_white_border,
    has_small_asterisk_mark,
    preprocess_for_ocr,
    remove_grid_lines,
)
from farmer_card_studio.ocr.tesseract_runner import OcrWord, TesseractRunner


@dataclass
class OcrFieldResult:
    raw_text: str
    normalized: str
    confidence: Optional[float]
    method: str
    uncertain: bool = False


def clean_whitespace(text: str) -> str:
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    return " ".join(ln for ln in lines if ln).strip()


def normalize_numeric_str(text: str) -> str:
    """Preserve digits, leading zeros, underscores, slashes, asterisks, decimal points."""
    return re.sub(r"\s+", "", text.strip())


def _match_label_end_x(
    words: Sequence[OcrWord],
    label_tokens: Sequence[str],
    crop_w: int,
) -> Optional[int]:
    """Find right edge (px) of a cell's English label prefix using word boxes."""
    if not words:
        return None
    norm_targets = [re.sub(r"[^a-z0-9]", "", t.lower()) for t in label_tokens if t.strip()]
    if not norm_targets:
        return None

    # Sort words by reading order (left-to-right on single-line cells avoids y-bucket splits)
    y_span = max(w.top for w in words) - min(w.top for w in words)
    if y_span <= 24:
        ordered = sorted(words, key=lambda w: w.left)
    else:
        ordered = sorted(words, key=lambda w: (w.top // 28, w.left))
    matched_idx = -1
    t_idx = 0
    for i, w in enumerate(ordered):
        wt = re.sub(r"[^a-z0-9]", "", w.text.lower())
        if not wt:
            continue
        target = norm_targets[t_idx]
        if wt == target or (len(target) >= 3 and (wt.startswith(target) or target.startswith(wt))):
            matched_idx = i
            t_idx += 1
            if t_idx >= len(norm_targets):
                break
        elif t_idx > 0 and i <= matched_idx + 2:
            # Allow skipping a single short punctuation/OCR-split token
            if t_idx + 1 < len(norm_targets):
                nxt = norm_targets[t_idx + 1]
                if wt == nxt or (len(nxt) >= 4 and wt.startswith(nxt[:4])):
                    matched_idx = i
                    t_idx += 2
                    if t_idx >= len(norm_targets):
                        break
        elif t_idx == 0 and i >= 4:
            break

    if matched_idx < 0 or t_idx < max(1, len(norm_targets) - 1):
        return None
    end_x = ordered[matched_idx].right
    if end_x >= crop_w - 6:
        return crop_w
    return end_x


def ocr_labeled_cell_value(
    runner: TesseractRunner,
    page_img: np.ndarray,
    cell_rect: Tuple[int, int, int, int],
    label_tokens: Sequence[str],
    *,
    value_lang: str = "eng",
    is_numeric: bool = False,
    whitelist: Optional[str] = None,
    allow_blank: bool = True,
) -> OcrFieldResult:
    """OCR a bordered cell containing an English label on the left and value on the right.

    Step 1: Find the label word-boxes using `eng` to locate exact value start X.
    Step 2: Crop ONLY the value region right of the label, clean borders, and OCR
            using `value_lang` (e.g., `ben` for Bengali, `eng` for English/digits).
    """
    raw_crop = crop_with_white_border(page_img, cell_rect, pad_px=0, trim_border=3)
    cleaned = remove_grid_lines(raw_crop)
    padded = cv2.copyMakeBorder(cleaned, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
    h, w = cleaned.shape[:2]

    eng_words = runner.ocr_words(
        preprocess_for_ocr(padded, scale=1.5, mode="gray"),
        lang="eng",
        psm=7,
    )
    # Map word coordinates back to `cleaned` space
    scaled_words = [
        OcrWord(
            text=ew.text,
            left=int(round(ew.left / 1.5)) - 12,
            top=int(round(ew.top / 1.5)) - 12,
            width=int(round(ew.width / 1.5)),
            height=int(round(ew.height / 1.5)),
            conf=ew.conf,
            line_num=ew.line_num,
            block_num=ew.block_num,
            par_num=ew.par_num,
        )
        for ew in eng_words
    ]
    if not scaled_words:
        # Retry with psm 6 in case of slight line wrap
        eng_words = runner.ocr_words(
            preprocess_for_ocr(padded, scale=1.5, mode="gray"),
            lang="eng",
            psm=6,
        )
        scaled_words = [
            OcrWord(
                text=ew.text,
                left=int(round(ew.left / 1.5)) - 12,
                top=int(round(ew.top / 1.5)) - 12,
                width=int(round(ew.width / 1.5)),
                height=int(round(ew.height / 1.5)),
                conf=ew.conf,
                line_num=ew.line_num,
                block_num=ew.block_num,
                par_num=ew.par_num,
            )
            for ew in eng_words
        ]

    label_end_x = _match_label_end_x(scaled_words, label_tokens, w)
    if label_end_x is None:
        # Fallback: strip known label prefix from combined eng text only when value is eng
        if value_lang == "eng":
            full_text = " ".join(ew.text for ew in sorted(scaled_words, key=lambda x: x.left))
            val = _strip_prefix_regex(full_text, label_tokens)
            confs = [ew.conf for ew in scaled_words if ew.conf >= 0]
            avg = (sum(confs) / len(confs)) if confs else None
            if is_numeric:
                val = normalize_numeric_str(val)
            return OcrFieldResult(
                raw_text=full_text,
                normalized=val,
                confidence=avg,
                method="ocr_eng",
                uncertain=bool(val) and (avg is None or avg < 70.0),
            )
        # Cannot locate English label boundary for a local-language cell; flag uncertain
        return OcrFieldResult(
            raw_text="",
            normalized="",
            confidence=None,
            method=f"ocr_{value_lang}",
            uncertain=not allow_blank,
        )

    if label_end_x >= w - 10:
        return OcrFieldResult("", "", None, f"ocr_{value_lang}", uncertain=False)

    # Crop only the value slice to the right of the English label
    val_start = max(0, label_end_x + 4)
    val_slice = cleaned[:, val_start:]
    if val_slice.size == 0 or val_slice.shape[1] < 8:
        return OcrFieldResult("", "", None, f"ocr_{value_lang}", uncertain=False)

    # Quick ink density check to avoid hallucinating text on blank cells
    _, inv = cv2.threshold(val_slice, 200, 255, cv2.THRESH_BINARY_INV)
    ink_pixels = int((inv > 0).sum())
    if ink_pixels < 18:
        return OcrFieldResult("", "", None, f"ocr_{value_lang}", uncertain=False)

    # If English and we already have clean word boxes right of label_end_x, check numeric retry
    val_padded = cv2.copyMakeBorder(val_slice, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=255)
    if is_numeric:
        return ocr_numeric_crop(
            runner,
            val_padded,
            whitelist=whitelist or "0123456789.,/-_*",
            lang="eng",
        )

    # Dedicated script OCR on isolated value crop
    best_text, best_conf = "", None
    for scale, mode, psm in ((1.0, "gray", 7), (1.5, "gray", 7), (2.0, "gray", 7), (2.0, "otsu", 6)):
        prep = preprocess_for_ocr(val_padded, scale=scale, mode=mode)
        txt, conf, _ = runner.ocr_text_and_conf(prep, lang=value_lang, psm=psm, whitelist=whitelist)
        txt = clean_whitespace(txt)
        if txt and (
            best_conf is None
            or (conf is not None and conf > best_conf)
            or (not best_text)
        ):
            best_text = txt
            best_conf = conf
        if best_text and best_conf is not None and best_conf >= 82.0:
            break

    method = f"ocr_{value_lang}" if value_lang in ("eng", "ben", "hin") else "ocr_mixed"
    return OcrFieldResult(
        raw_text=best_text,
        normalized=best_text,
        confidence=best_conf,
        method=method,
        uncertain=bool(best_text) and (best_conf is None or best_conf < 65.0),
    )


def _strip_prefix_regex(text: str, label_tokens: Sequence[str]) -> str:
    tokens = [re.escape(t) for t in label_tokens if t.strip()]
    if not tokens:
        return clean_whitespace(text)
    pattern = r"^\s*" + r"[\s:'’\-]*".join(tokens) + r"[\s:'’\-]*"
    return clean_whitespace(re.sub(pattern, "", text, flags=re.IGNORECASE))


def ocr_numeric_crop(
    runner: TesseractRunner,
    crop_img: np.ndarray,
    *,
    whitelist: str = "0123456789.,/-_*",
    lang: str = "eng",
) -> OcrFieldResult:
    """OCR numeric/code text with multi-pass retry at native and higher resolutions."""
    # Check ink density first
    gray = crop_img if crop_img.ndim == 2 else cv2.cvtColor(crop_img, cv2.COLOR_BGR2GRAY)
    _, inv = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
    if int((inv > 0).sum()) < 10:
        return OcrFieldResult("", "", None, "ocr_numeric_retry", uncertain=False)

    attempts = [
        (1.0, "gray", 7),
        (1.0, "otsu", 7),
        (1.5, "gray", 7),
        (2.0, "gray", 7),
        (2.0, "gray", 6),
        (3.0, "otsu", 7),
        (3.0, "adaptive", 6),
    ]
    best_text = ""
    best_conf: Optional[float] = None
    used_retry = False
    for idx, (scale, mode, psm) in enumerate(attempts):
        prep = preprocess_for_ocr(crop_img, scale=scale, mode=mode)
        txt, conf, _ = runner.ocr_text_and_conf(
            prep, lang=lang, psm=psm, whitelist=whitelist
        )
        norm = normalize_numeric_str(txt)
        if not norm:
            continue
        if idx > 0:
            used_retry = True
        if best_conf is None or (conf is not None and conf > best_conf):
            best_text = txt.strip()
            best_conf = conf
            if conf is not None and conf >= 88.0:
                break

    norm_best = normalize_numeric_str(best_text)
    return OcrFieldResult(
        raw_text=best_text,
        normalized=norm_best,
        confidence=best_conf,
        method="ocr_numeric_retry" if used_retry else "ocr_eng",
        uncertain=bool(norm_best) and (best_conf is None or best_conf < 72.0),
    )


def ocr_asterisk_or_symbol_cell(
    runner: TesseractRunner,
    cell_crop: np.ndarray,
) -> OcrFieldResult:
    """Handle S/S cells that may contain '*' or short numeric/slash codes."""
    cleaned = remove_grid_lines(cell_crop)
    padded = cv2.copyMakeBorder(cleaned, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=255)
    # Try single-word/char OCR with punctuation whitelist
    for scale, mode, psm in ((3.0, "otsu", 10), (3.0, "gray", 7), (2.5, "adaptive", 8)):
        prep = preprocess_for_ocr(padded, scale=scale, mode=mode)
        txt, conf, _ = runner.ocr_text_and_conf(
            prep, lang="eng", psm=psm, whitelist="0123456789*/-._"
        )
        val = normalize_numeric_str(txt)
        if val:
            return OcrFieldResult(
                raw_text=txt,
                normalized=val,
                confidence=conf,
                method="ocr_numeric_retry",
                uncertain=conf is None or conf < 60.0,
            )
    # Fallback visual check for a small isolated asterisk mark
    if has_small_asterisk_mark(cleaned):
        return OcrFieldResult(
            raw_text="*",
            normalized="*",
            confidence=75.0,
            method="ocr_numeric_retry",
            uncertain=True,
        )
    return OcrFieldResult("", "", None, "ocr_eng", uncertain=False)


def ocr_region_generic(
    runner: TesseractRunner,
    page_img: np.ndarray,
    rect: Tuple[int, int, int, int],
    *,
    lang: str = "eng",
    psm: int = 6,
) -> OcrFieldResult:
    """Free-form OCR helper for operator-selected rectangles on the source viewer."""
    crop = crop_with_white_border(page_img, rect, pad_px=16, trim_border=1)
    cleaned = remove_grid_lines(crop)
    prep = preprocess_for_ocr(cleaned, scale=2.0, mode="gray")
    txt, conf, _ = runner.ocr_text_and_conf(prep, lang=lang, psm=psm)
    clean_txt = clean_whitespace(txt)
    if not clean_txt:
        prep = preprocess_for_ocr(cleaned, scale=2.5, mode="otsu")
        txt, conf, _ = runner.ocr_text_and_conf(prep, lang=lang, psm=psm)
        clean_txt = clean_whitespace(txt)
    method = f"ocr_{lang}" if lang in ("eng", "ben", "hin") else "region_ocr"
    return OcrFieldResult(
        raw_text=txt.strip(),
        normalized=clean_txt,
        confidence=conf,
        method=method,
        uncertain=bool(clean_txt) and (conf is None or conf < 65.0),
    )
