"""OpenCV image preprocessing, deskew, dark-band detection, and grid extraction."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

import cv2
import numpy as np


@dataclass
class GridCellRect:
    row: int
    col: int
    x0: int
    y0: int
    x1: int
    y1: int


@dataclass
class DetectedGrid:
    x_lines: List[int]
    y_lines: List[int]
    bbox: Tuple[int, int, int, int]  # (x0, y0, x1, y1)

    @property
    def num_rows(self) -> int:
        return max(0, len(self.y_lines) - 1)

    @property
    def num_cols(self) -> int:
        return max(0, len(self.x_lines) - 1)

    def cell_rect(self, row: int, col: int, pad: int = 0) -> Tuple[int, int, int, int]:
        x0 = self.x_lines[col] + pad
        y0 = self.y_lines[row] + pad
        x1 = self.x_lines[col + 1] - pad
        y1 = self.y_lines[row + 1] - pad
        if x1 <= x0:
            x0, x1 = self.x_lines[col], self.x_lines[col + 1]
        if y1 <= y0:
            y0, y1 = self.y_lines[row], self.y_lines[row + 1]
        return (x0, y0, x1, y1)


def to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def rotate_image_90s(img: np.ndarray, degrees_cw: int) -> np.ndarray:
    deg = degrees_cw % 360
    if deg == 90:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    if deg == 180:
        return cv2.rotate(img, cv2.ROTATE_180)
    if deg == 270:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return img


def estimate_skew_angle(img: np.ndarray, max_deg: float = 8.0) -> float:
    """Estimate small page skew angle in degrees from long horizontal lines."""
    gray = to_gray(img)
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    h, w = gray.shape[:2]
    min_len = max(60, int(w * 0.25))
    lines = cv2.HoughLinesP(
        edges, 1, np.pi / 720, threshold=100, minLineLength=min_len, maxLineGap=20
    )
    if lines is None:
        return 0.0
    angles: List[float] = []
    for line in lines:
        x1, y1, x2, y2 = line[0]
        dx = x2 - x1
        dy = y2 - y1
        if abs(dx) < 20:
            continue
        ang = float(np.degrees(np.arctan2(dy, dx)))
        if abs(ang) <= max_deg:
            angles.append(ang)
    if not angles:
        return 0.0
    median = float(np.median(angles))
    return 0.0 if abs(median) < 0.15 else median


def deskew_image(img: np.ndarray, max_deg: float = 8.0) -> Tuple[np.ndarray, float]:
    angle = estimate_skew_angle(img, max_deg=max_deg)
    if angle == 0.0:
        return img, 0.0
    h, w = img.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle, 1.0)
    border = (255, 255, 255) if img.ndim == 3 else 255
    rotated = cv2.warpAffine(
        img, mat, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=border
    )
    return rotated, angle


def cluster_positions(coords: List[int], tol: int = 8) -> List[int]:
    if not coords:
        return []
    coords = sorted(coords)
    clusters: List[List[int]] = [[coords[0]]]
    for c in coords[1:]:
        if c - clusters[-1][-1] <= tol:
            clusters[-1].append(c)
        else:
            clusters.append([c])
    return [int(round(sum(cl) / len(cl))) for cl in clusters]


def detect_dark_header_bands(
    img: np.ndarray,
    *,
    min_width_ratio: float = 0.45,
    min_height_px: int = 18,
    max_height_ratio: float = 0.08,
    dark_thresh: int = 115,
) -> List[Tuple[int, int, int, int]]:
    """Find dark horizontal section header bars (e.g., Farmer Details, Land Ownership Details)."""
    gray = to_gray(img)
    h, w = gray.shape[:2]
    # Dark pixels mask (section banners are dark gray with white text inside)
    dark = (gray < dark_thresh).astype(np.uint8) * 255
    # Close horizontally to bridge white letters inside the bar
    close_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(25, w // 40), 5))
    closed = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, close_k)
    # Remove thin lines by opening vertically
    open_k = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(12, min_height_px - 4)))
    opened = cv2.morphologyEx(closed, cv2.MORPH_OPEN, open_k)

    contours, _ = cv2.findContours(opened, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    bands: List[Tuple[int, int, int, int]] = []
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw >= w * min_width_ratio and min_height_px <= bh <= h * max_height_ratio:
            bands.append((x, y, x + bw, y + bh))
    bands.sort(key=lambda b: b[1])
    return bands


def remove_grid_lines(
    img: np.ndarray,
    *,
    horiz_frac: float = 0.55,
    vert_frac: float = 0.55,
) -> np.ndarray:
    """Remove long horizontal/vertical table borders while keeping text intact."""
    gray = to_gray(img)
    if gray.size == 0:
        return gray
    h, w = gray.shape[:2]
    # Otsu binarize inverted (ink = white)
    _, inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)

    out = gray.copy()
    if w >= 40:
        hk = max(20, int(w * horiz_frac))
        h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (hk, 1))
        h_lines = cv2.morphologyEx(inv, cv2.MORPH_OPEN, h_kernel)
        h_lines = cv2.dilate(h_lines, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 3)))
        out[h_lines > 0] = 255

    if h >= 40:
        vk = max(20, int(h * vert_frac))
        v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, vk))
        v_lines = cv2.morphologyEx(inv, cv2.MORPH_OPEN, v_kernel)
        v_lines = cv2.dilate(v_lines, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 1)))
        out[v_lines > 0] = 255
    return out


def crop_with_white_border(
    img: np.ndarray,
    rect: Tuple[int, int, int, int],
    *,
    pad_px: int = 16,
    trim_border: int = 2,
) -> np.ndarray:
    """Safely crop a rectangle, optionally trim inner line remnants, add white border."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = rect
    x0 = max(0, min(w - 1, x0 + trim_border))
    y0 = max(0, min(h - 1, y0 + trim_border))
    x1 = max(x0 + 1, min(w, x1 - trim_border))
    y1 = max(y0 + 1, min(h, y1 - trim_border))
    crop = img[y0:y1, x0:x1]
    if pad_px <= 0:
        return crop
    val = (255, 255, 255) if crop.ndim == 3 else 255
    return cv2.copyMakeBorder(
        crop, pad_px, pad_px, pad_px, pad_px, cv2.BORDER_CONSTANT, value=val
    )


def detect_table_grid(
    img: np.ndarray,
    region: Tuple[int, int, int, int],
    *,
    min_h_ratio: float = 0.65,
    min_v_ratio: float = 0.45,
) -> Optional[DetectedGrid]:
    """Detect row/column lines inside a region using morphological line extraction."""
    h_img, w_img = img.shape[:2]
    rx0, ry0, rx1, ry1 = region
    rx0 = max(0, rx0)
    ry0 = max(0, ry0)
    rx1 = min(w_img, rx1)
    ry1 = min(h_img, ry1)
    if rx1 - rx0 < 40 or ry1 - ry0 < 20:
        return None

    gray = to_gray(img[ry0:ry1, rx0:rx1])
    rh, rw = gray.shape[:2]
    _, inv = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)

    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(30, int(rw * 0.25)), 1))
    h_mask = cv2.morphologyEx(inv, cv2.MORPH_OPEN, h_kernel)
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(15, int(rh * 0.25))))
    v_mask = cv2.morphologyEx(inv, cv2.MORPH_OPEN, v_kernel)

    # Projection profiles find strong continuous horizontal & vertical rules
    h_proj = (h_mask > 0).sum(axis=1)
    y_candidates = [int(y) for y in range(rh) if h_proj[y] >= rw * min_h_ratio]
    y_lines_rel = cluster_positions(y_candidates, tol=8)

    if len(y_lines_rel) >= 2:
        table_y0, table_y1 = y_lines_rel[0], y_lines_rel[-1]
        table_h = max(1, table_y1 - table_y0)
        # Re-run vertical projection restricted to table vertical span for accuracy
        v_sub = v_mask[table_y0:table_y1, :]
        v_proj = (v_sub > 0).sum(axis=0)
        x_candidates = [int(x) for x in range(rw) if v_proj[x] >= table_h * min_v_ratio]
    else:
        v_proj = (v_mask > 0).sum(axis=0)
        x_candidates = [int(x) for x in range(rw) if v_proj[x] >= rh * min_v_ratio]

    x_lines_rel = cluster_positions(x_candidates, tol=8)
    if len(y_lines_rel) < 2 or len(x_lines_rel) < 2:
        return None

    x_lines = [rx0 + x for x in x_lines_rel]
    y_lines = [ry0 + y for y in y_lines_rel]
    return DetectedGrid(
        x_lines=x_lines,
        y_lines=y_lines,
        bbox=(x_lines[0], y_lines[0], x_lines[-1], y_lines[-1]),
    )


def detect_all_grid_boxes(
    img: np.ndarray,
    region: Tuple[int, int, int, int],
) -> List[Tuple[int, int, int, int]]:
    """Find individual bordered rectangle cells via horizontal/vertical morphology."""
    h_img, w_img = img.shape[:2]
    rx0, ry0, rx1, ry1 = max(0, region[0]), max(0, region[1]), min(w_img, region[2]), min(h_img, region[3])
    if rx1 - rx0 < 40 or ry1 - ry0 < 15:
        return []
    gray = to_gray(img[ry0:ry1, rx0:rx1])
    rh, rw = gray.shape[:2]
    _, inv = cv2.threshold(gray, 195, 255, cv2.THRESH_BINARY_INV)

    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(25, rw // 18), 1))
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(12, rh // 10)))
    grid = cv2.bitwise_or(
        cv2.morphologyEx(inv, cv2.MORPH_OPEN, hk),
        cv2.morphologyEx(inv, cv2.MORPH_OPEN, vk),
    )
    grid = cv2.dilate(grid, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    contours, hierarchy = cv2.findContours(grid, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return []

    boxes: List[Tuple[int, int, int, int]] = []
    for idx, cnt in enumerate(contours):
        # Prefer leaf contours (inner bordered cells)
        child_idx = hierarchy[0][idx][2]
        if child_idx != -1:
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw >= 50 and bh >= 18 and bw < rw * 0.99 and bh < rh * 0.99:
            boxes.append((rx0 + x, ry0 + y, rx0 + x + bw, ry0 + y + bh))
    # Sort top-to-bottom (row tolerance 15 px), then left-to-right
    boxes.sort(key=lambda b: (b[1] // 18, b[0]))
    return boxes


def preprocess_for_ocr(
    img: np.ndarray,
    *,
    scale: float = 1.0,
    mode: str = "gray",
) -> np.ndarray:
    """Prepare a cropped image for Tesseract OCR.

    mode: "gray", "otsu", "adaptive", "sharpen", "contrast"
    """
    gray = to_gray(img)
    if gray.size == 0:
        return gray
    if scale != 1.0:
        gray = cv2.resize(
            gray,
            None,
            fx=scale,
            fy=scale,
            interpolation=cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA,
        )
    if mode == "otsu":
        _, out = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
        return out
    if mode == "adaptive":
        return cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 25, 11
        )
    if mode == "sharpen":
        blur = cv2.GaussianBlur(gray, (0, 0), 1.2)
        return cv2.addWeighted(gray, 1.6, blur, -0.6, 0)
    if mode == "contrast":
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        return clahe.apply(gray)
    return gray


def has_small_asterisk_mark(cell_img: np.ndarray) -> bool:
    """Detect if a nearly empty S/S cell contains a tiny isolated mark like '*'."""
    gray = to_gray(cell_img)
    if gray.size == 0:
        return False
    _, inv = cv2.threshold(gray, 190, 255, cv2.THRESH_BINARY_INV)
    # Remove edges touching border
    h, w = inv.shape[:2]
    margin = 4
    if h <= margin * 2 or w <= margin * 2:
        return False
    inner = inv[margin : h - margin, margin : w - margin]
    num_labels, _, stats, _ = cv2.connectedComponentsWithStats(inner)
    if num_labels <= 1:
        return False
    areas = [int(stats[i, cv2.CC_STAT_AREA]) for i in range(1, num_labels)]
    max_area = max(areas)
    total_ink = sum(areas)
    # An asterisk is a single small compact blob in the upper/left cell area
    if 15 <= total_ink <= 900 and len(areas) <= 3 and max_area >= total_ink * 0.55:
        idx = 1 + areas.index(max_area)
        bw = int(stats[idx, cv2.CC_STAT_WIDTH])
        bh = int(stats[idx, cv2.CC_STAT_HEIGHT])
        if 4 <= bw <= 45 and 4 <= bh <= 45:
            ratio = bw / max(1, bh)
            if 0.5 <= ratio <= 2.0:
                return True
    return False
