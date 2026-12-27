"""Core data models with field-level provenance and validation state."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple


class FieldStatus(str, Enum):
    MISSING = "missing"
    EXTRACTED = "extracted"
    UNCERTAIN = "uncertain"
    MANUAL = "manual"
    CONFLICT = "conflict"


class ExtractionMethod(str, Enum):
    NONE = "none"
    NATIVE_TEXT = "native_text"
    OCR_ENG = "ocr_eng"
    OCR_BEN = "ocr_ben"
    OCR_HIN = "ocr_hin"
    OCR_MIXED = "ocr_mixed"
    OCR_NUMERIC_RETRY = "ocr_numeric_retry"
    REGION_OCR = "region_ocr"
    MANUAL = "manual"


@dataclass
class BBox:
    """Normalized bounding box in [0.0, 1.0] page coordinates."""

    x0: float
    y0: float
    x1: float
    y1: float

    def clamp(self) -> "BBox":
        x0 = max(0.0, min(1.0, self.x0))
        y0 = max(0.0, min(1.0, self.y0))
        x1 = max(0.0, min(1.0, self.x1))
        y1 = max(0.0, min(1.0, self.y1))
        if x1 < x0:
            x0, x1 = x1, x0
        if y1 < y0:
            y0, y1 = y1, y0
        return BBox(x0, y0, x1, y1)

    def to_pixel_rect(self, width: int, height: int) -> Tuple[int, int, int, int]:
        c = self.clamp()
        return (
            int(round(c.x0 * width)),
            int(round(c.y0 * height)),
            int(round(c.x1 * width)),
            int(round(c.y1 * height)),
        )

    @classmethod
    def from_pixel_rect(
        cls, x0: int, y0: int, x1: int, y1: int, width: int, height: int
    ) -> "BBox":
        if width <= 0 or height <= 0:
            return cls(0.0, 0.0, 0.0, 0.0)
        return cls(x0 / width, y0 / height, x1 / width, y1 / height).clamp()


@dataclass
class Provenance:
    """Source tracking metadata for any extracted field or table cell."""

    raw_text: str = ""
    page: Optional[int] = None  # 0-based page index
    bbox: Optional[BBox] = None
    method: ExtractionMethod = ExtractionMethod.NONE
    confidence: Optional[float] = None  # 0.0 - 100.0 when available
    manually_edited: bool = False
    note: str = ""


@dataclass
class FieldValue:
    """Single editable field preserving raw OCR value and normalized value."""

    value: str = ""
    status: FieldStatus = FieldStatus.MISSING
    provenance: Provenance = field(default_factory=Provenance)

    def set_extracted(
        self,
        raw_text: str,
        normalized: Optional[str] = None,
        *,
        page: Optional[int] = None,
        bbox: Optional[BBox] = None,
        method: ExtractionMethod = ExtractionMethod.OCR_ENG,
        confidence: Optional[float] = None,
        uncertain: bool = False,
        note: str = "",
    ) -> None:
        text = normalized if normalized is not None else raw_text
        self.value = text
        if not text.strip():
            self.status = FieldStatus.MISSING
        elif uncertain or (confidence is not None and confidence < 65.0):
            self.status = FieldStatus.UNCERTAIN
        else:
            self.status = FieldStatus.EXTRACTED
        self.provenance = Provenance(
            raw_text=raw_text,
            page=page,
            bbox=bbox,
            method=method,
            confidence=confidence,
            manually_edited=False,
            note=note,
        )

    def set_manual(self, text: str) -> None:
        self.value = text
        self.provenance.manually_edited = True
        if not self.provenance.method or self.provenance.method == ExtractionMethod.NONE:
            self.provenance.method = ExtractionMethod.MANUAL
        self.status = FieldStatus.MANUAL if text.strip() else FieldStatus.MISSING

    def mark_conflict(self, note: str = "") -> None:
        self.status = FieldStatus.CONFLICT
        if note:
            self.provenance.note = note

    def clone(self) -> "FieldValue":
        return deepcopy(self)


# Canonical field keys for FarmerRecord
FIELD_KEYS: Tuple[str, ...] = (
    "enrollment_number",
    "farmer_id",
    "farmer_name_en",
    "farmer_name_local",
    "gender",
    "caste_category",
    "dob",
    "printed_age",
    "identifier_name_en",
    "identifier_name_local",
    "relationship",
    "mobile",
    "email",
    "address_en",
    "address_local",
    "farmer_type",
    "occupations",
    "aadhaar_last4",
    "total_land_area_ha",
    "num_lands_owned",
    "annexure_date",
    "annexure_farmer_name",
)

# Canonical 14 cell keys (12 original columns with total & assigned split into ha/acre)
LAND_CELL_KEYS: Tuple[str, ...] = (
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
    "total_area_ha",
    "total_area_acre",
    "assigned_area_ha",
    "assigned_area_acre",
)


@dataclass
class LandRow:
    """One land plot row preserving all 12 source columns (area split into ha & acre)."""

    cells: Dict[str, FieldValue] = field(
        default_factory=lambda: {k: FieldValue() for k in LAND_CELL_KEYS}
    )

    def get(self, key: str) -> str:
        fv = self.cells.get(key)
        return fv.value if fv else ""

    def set_value(self, key: str, value: str, *, manual: bool = False) -> None:
        if key not in self.cells:
            self.cells[key] = FieldValue()
        if manual:
            self.cells[key].set_manual(value)
        else:
            self.cells[key].value = value
            if not value.strip():
                self.cells[key].status = FieldStatus.MISSING

    def is_completely_blank(self) -> bool:
        return all(not fv.value.strip() for fv in self.cells.values())

    def clone(self) -> "LandRow":
        return deepcopy(self)


@dataclass
class PhotoData:
    """Extracted or operator-uploaded portrait image metadata."""

    image_bytes: Optional[bytes] = None  # PNG bytes in memory only (no disk leak)
    source: str = "none"  # "none", "embedded", "crop", "upload"
    page: Optional[int] = None
    bbox: Optional[BBox] = None
    rotation_deg: int = 0  # 0, 90, 180, 270
    zoom: float = 1.0  # >= 0.5, <= 3.0
    offset_x: float = 0.0  # normalized -1.0 .. 1.0
    offset_y: float = 0.0  # normalized -1.0 .. 1.0

    def is_present(self) -> bool:
        return bool(self.image_bytes)

    def reset_transform(self) -> None:
        self.rotation_deg = 0
        self.zoom = 1.0
        self.offset_x = 0.0
        self.offset_y = 0.0

    def clear(self) -> None:
        self.image_bytes = None
        self.source = "none"
        self.page = None
        self.bbox = None
        self.reset_transform()

    def clone(self) -> "PhotoData":
        return deepcopy(self)


@dataclass
class UnmatchedTextItem:
    page: int
    bbox: Optional[BBox]
    text: str
    section: str = "unmatched"  # "unmatched" or "annexure"


@dataclass
class ValidationIssue:
    code: str
    severity: str  # "info", "warning", "error"
    message_en: str
    message_bn: str
    field_key: Optional[str] = None
    row_index: Optional[int] = None


@dataclass
class ValidationSummary:
    assigned_sum_ha: str = ""  # Decimal formatted string
    printed_total_ha: str = ""
    total_matches: Optional[bool] = None
    row_count: int = 0
    printed_count: Optional[int] = None
    count_matches: Optional[bool] = None
    farmer_id_valid: bool = False
    issues: List[ValidationIssue] = field(default_factory=list)
    review_required: bool = False

    def has_errors(self) -> bool:
        return any(i.severity == "error" for i in self.issues)

    def has_warnings(self) -> bool:
        return any(i.severity in ("warning", "error") for i in self.issues)


@dataclass
class FarmerRecord:
    """Complete customer record held strictly in memory."""

    fields: Dict[str, FieldValue] = field(
        default_factory=lambda: {k: FieldValue() for k in FIELD_KEYS}
    )
    land_rows: List[LandRow] = field(default_factory=list)
    photo: PhotoData = field(default_factory=PhotoData)
    unmatched_items: List[UnmatchedTextItem] = field(default_factory=list)
    annexure_text: str = ""
    local_language: str = "ben"  # "ben" default; optional "hin"
    source_page_count: int = 0
    review_confirmed: bool = False
    dirty: bool = False

    def get(self, key: str) -> str:
        fv = self.fields.get(key)
        return fv.value if fv else ""

    def field(self, key: str) -> FieldValue:
        if key not in self.fields:
            self.fields[key] = FieldValue()
        return self.fields[key]

    def set_manual(self, key: str, value: str) -> None:
        self.field(key).set_manual(value)
        self.dirty = True

    def reset(self) -> None:
        self.fields = {k: FieldValue() for k in FIELD_KEYS}
        self.land_rows = []
        self.photo.clear()
        self.unmatched_items = []
        self.annexure_text = ""
        self.local_language = "ben"
        self.source_page_count = 0
        self.review_confirmed = False
        self.dirty = False

    def clone(self) -> "FarmerRecord":
        return deepcopy(self)


@dataclass
class CardSettings:
    """Non-PII rendering and print preferences."""

    width_mm: float = 85.60
    height_mm: float = 53.98
    export_dpi: int = 300  # 300 or 600
    card_language: str = "bn"  # "bn" or "en"
    mask_mobile: bool = False
    include_qr: bool = False  # OFF by default; only enabled after review
    show_aadhaar_last4: bool = False  # hidden by default
    include_crop_marks: bool = False
    a4_side_by_side: bool = False
    jpeg_quality: int = 95
    front_offset_x_mm: float = 0.0
    front_offset_y_mm: float = 0.0
    back_offset_x_mm: float = 0.0
    back_offset_y_mm: float = 0.0
    rotate_back_180: bool = False

    def pixel_size(self, dpi: Optional[int] = None) -> Tuple[int, int]:
        d = dpi if dpi is not None else self.export_dpi
        return (
            int(round(self.width_mm / 25.4 * d)),
            int(round(self.height_mm / 25.4 * d)),
        )


@dataclass
class PageInfo:
    """Non-PII metadata describing one inspected PDF page."""

    index: int
    width_pt: float
    height_pt: float
    is_landscape: bool
    native_char_count: int
    embedded_image_count: int
    rotation_deg: int = 0
    is_scanned: bool = True


@dataclass
class ExtractionResult:
    """Container returned by the background extraction worker."""

    record: FarmerRecord
    pages: List[PageInfo] = field(default_factory=list)
    rendered_page_paths: List[str] = field(default_factory=list)  # temp paths only
    warnings: List[str] = field(default_factory=list)
    template_matched: bool = False
    elapsed_sec: float = 0.0
    cancelled: bool = False
    error_message: str = ""
