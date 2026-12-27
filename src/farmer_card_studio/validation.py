"""Validation and Decimal reconciliation for Farmer Card Studio."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import List, Optional, Tuple

from farmer_card_studio.models import (
    FarmerRecord,
    FieldStatus,
    ValidationIssue,
    ValidationSummary,
)

# Normalized numeric pattern: digits, optional decimal point, optional leading sign
_DECIMAL_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$")
_FARMER_ID_RE = re.compile(r"^\d{6,20}$")
_DATE_RE = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$")


def parse_decimal_strict(raw: str) -> Optional[Decimal]:
    """Parse a string to Decimal without guessing or converting '*' to zero."""
    if raw is None:
        return None
    s = raw.strip()
    if not s or "*" in s or s in ("-", "_", "/", "N/A", "NA"):
        return None
    # Reject values containing ambiguous non-numeric characters
    s_clean = s.replace(",", "")
    if not _DECIMAL_RE.match(s_clean):
        return None
    try:
        return Decimal(s_clean)
    except InvalidOperation:
        return None


def format_decimal_6(val: Decimal) -> str:
    """Format Decimal with up to 6 fractional places without losing precision."""
    # If more than 6 decimals exist, preserve full normalized string instead of rounding.
    s = format(val, "f")
    if "." in s:
        whole, frac = s.split(".", 1)
        if len(frac) <= 6:
            return f"{whole}.{frac.ljust(6, '0')}"
        return s.rstrip("0") or whole
    return f"{s}.000000"


def normalize_name_for_compare(name: str) -> str:
    """Normalize whitespace and case only for duplicate/conflict checks."""
    return re.sub(r"\s+", " ", (name or "").strip()).casefold()


def normalize_date_str(raw: str) -> Optional[Tuple[int, int, int]]:
    s = (raw or "").strip()
    m = _DATE_RE.match(s)
    if not m:
        return None
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if 1 <= mo <= 12 and 1 <= d <= 31 and 1900 <= y <= 2100:
        return (d, mo, y)
    return None


def validate_record(record: FarmerRecord) -> ValidationSummary:
    """Validate Farmer ID, land totals, row counts, and cross-page conflicts."""
    summary = ValidationSummary()
    issues: List[ValidationIssue] = []

    # 1. Farmer ID check (never substitute enrollment, mobile, or Aadhaar)
    farmer_id = record.get("farmer_id").strip()
    enrollment = record.get("enrollment_number").strip()
    mobile = record.get("mobile").strip()
    aadhaar_last4 = record.get("aadhaar_last4").strip()

    if not farmer_id:
        issues.append(
            ValidationIssue(
                code="MISSING_FARMER_ID",
                severity="error",
                message_en="Farmer ID is missing. Complete manually before QR or final print.",
                message_bn="ফার্মার আইডি পাওয়া যায়নি। QR বা চূড়ান্ত প্রিন্টের আগে হাতে লিখুন।",
                field_key="farmer_id",
            )
        )
    elif not _FARMER_ID_RE.match(farmer_id):
        issues.append(
            ValidationIssue(
                code="INVALID_FARMER_ID",
                severity="warning",
                message_en="Farmer ID format looks unusual. Verify against the original receipt.",
                message_bn="ফার্মার আইডির ফরম্যাট অস্বাভাবিক। মূল রসিদের সাথে মিলিয়ে দেখুন।",
                field_key="farmer_id",
            )
        )
    else:
        summary.farmer_id_valid = True

    if farmer_id and enrollment and farmer_id == enrollment:
        issues.append(
            ValidationIssue(
                code="ID_EQUALS_ENROLLMENT",
                severity="error",
                message_en="Farmer ID matches Enrollment Number. Verify they were not swapped.",
                message_bn="ফার্মার আইডি ও এনরোলমেন্ট নম্বর একই! যাচাই করুন।",
                field_key="farmer_id",
            )
        )
        summary.farmer_id_valid = False

    if farmer_id and mobile and farmer_id == mobile:
        issues.append(
            ValidationIssue(
                code="ID_EQUALS_MOBILE",
                severity="error",
                message_en="Farmer ID matches Mobile Number. Never substitute mobile for Farmer ID.",
                message_bn="ফার্মার আইডি ও মোবাইল নম্বর একই! যাচাই করুন।",
                field_key="farmer_id",
            )
        )
        summary.farmer_id_valid = False

    # 2. Optional masked Aadhaar last-4 validation
    if aadhaar_last4 and not re.match(r"^\d{4}$", aadhaar_last4):
        issues.append(
            ValidationIssue(
                code="INVALID_AADHAAR_LAST4",
                severity="warning",
                message_en="Enter only the last 4 digits of Aadhaar (never full Aadhaar).",
                message_bn="শুধুমাত্র আধারের শেষ ৪ সংখ্যা দিন (পূর্ণ আধার নয়)।",
                field_key="aadhaar_last4",
            )
        )

    # 3. Cross-check annexure farmer name vs page 1 farmer name (no PII in message)
    name_en = record.get("farmer_name_en").strip()
    annex_name = record.get("annexure_farmer_name").strip()
    if name_en and annex_name:
        n1 = normalize_name_for_compare(name_en)
        n2 = normalize_name_for_compare(annex_name)
        if n1 != n2:
            # Allow minor OCR spacing/punctuation differences as warning, else conflict
            c1 = re.sub(r"[^a-z0-9]", "", n1)
            c2 = re.sub(r"[^a-z0-9]", "", n2)
            if c1 != c2:
                issues.append(
                    ValidationIssue(
                        code="NAME_CONFLICT",
                        severity="error",
                        message_en="Page 1 farmer name conflicts with Page 2 annexure name. Review carefully.",
                        message_bn="পৃষ্ঠা ১ ও পৃষ্ঠা ২-এর কৃষকের নামের মধ্যে অমিল আছে। অবশ্যই যাচাই করুন।",
                        field_key="annexure_farmer_name",
                    )
                )

    # 4. Date of Birth & Annexure Date sanity
    dob = record.get("dob").strip()
    if dob and normalize_date_str(dob) is None:
        issues.append(
            ValidationIssue(
                code="INVALID_DOB",
                severity="warning",
                message_en="Date of Birth format could not be parsed (expected DD/MM/YYYY).",
                message_bn="জন্মতারিখের ফরম্যাট যাচাই করুন (DD/MM/YYYY)।",
                field_key="dob",
            )
        )

    annex_date = record.get("annexure_date").strip()
    if dob and annex_date and dob == annex_date:
        issues.append(
            ValidationIssue(
                code="DOB_EQUALS_ANNEXURE_DATE",
                severity="warning",
                message_en="DOB equals Annexure Date. Confirm they were not swapped.",
                message_bn="জন্মতারিখ ও সংযোজনীর তারিখ একই দেখাচ্ছে। যাচাই করুন।",
                field_key="dob",
            )
        )

    # 5. Decimal land area summing (no rounding before summing)
    rows = [r for r in record.land_rows if not r.is_completely_blank()]
    summary.row_count = len(rows)

    assigned_sum = Decimal("0")
    unparseable_assigned = 0
    for idx, row in enumerate(rows):
        raw_assigned = row.get("assigned_area_ha").strip()
        if not raw_assigned:
            unparseable_assigned += 1
            issues.append(
                ValidationIssue(
                    code="MISSING_ASSIGNED_AREA",
                    severity="warning",
                    message_en=f"Row {idx + 1}: Assigned Area (ha) is blank.",
                    message_bn=f"সারি {idx + 1}: বরাদ্দকৃত জমি (হেক্টর) খালি আছে।",
                    row_index=idx,
                )
            )
            continue
        dec = parse_decimal_strict(raw_assigned)
        if dec is None:
            unparseable_assigned += 1
            issues.append(
                ValidationIssue(
                    code="UNPARSEABLE_ASSIGNED_AREA",
                    severity="error",
                    message_en=f"Row {idx + 1}: Assigned Area (ha) is not a valid decimal number.",
                    message_bn=f"সারি {idx + 1}: বরাদ্দকৃত জমি (হেক্টর) সঠিক দশমিক সংখ্যা নয়।",
                    row_index=idx,
                )
            )
        else:
            assigned_sum += dec

    summary.assigned_sum_ha = format_decimal_6(assigned_sum) if rows else "0.000000"

    # Compare with printed total (never overwrite printed total)
    printed_total_raw = record.get("total_land_area_ha").strip()
    summary.printed_total_ha = printed_total_raw
    if printed_total_raw:
        printed_total = parse_decimal_strict(printed_total_raw)
        if printed_total is None:
            summary.total_matches = False
            issues.append(
                ValidationIssue(
                    code="UNPARSEABLE_PRINTED_TOTAL",
                    severity="warning",
                    message_en="Printed Total Land Area (ha) is not a valid decimal. Verify manually.",
                    message_bn="মুদ্রিত মোট জমি (হেক্টর) সঠিক সংখ্যা নয়। হাতে যাচাই করুন।",
                    field_key="total_land_area_ha",
                )
            )
        elif unparseable_assigned > 0:
            summary.total_matches = False
            issues.append(
                ValidationIssue(
                    code="TOTAL_INCOMPLETE_ROWS",
                    severity="warning",
                    message_en="Cannot confirm total land area because some rows are missing or invalid.",
                    message_bn="কিছু সারির জমির মান অসম্পূর্ণ থাকায় মোট জমি মেলানো যায়নি।",
                    field_key="total_land_area_ha",
                )
            )
        else:
            diff = abs(assigned_sum - printed_total)
            summary.total_matches = diff == Decimal("0")
            if not summary.total_matches:
                issues.append(
                    ValidationIssue(
                        code="TOTAL_MISMATCH",
                        severity="error",
                        message_en=(
                            f"Assigned sum ({summary.assigned_sum_ha} ha) does not match "
                            f"printed total ({printed_total_raw} ha)."
                        ),
                        message_bn=(
                            f"বরাদ্দকৃত জমির যোগফল ({summary.assigned_sum_ha} হে.) এবং "
                            f"মুদ্রিত মোট ({printed_total_raw} হে.) মিলছে না।"
                        ),
                        field_key="total_land_area_ha",
                    )
                )

    # Compare with printed count
    printed_count_raw = record.get("num_lands_owned").strip()
    if printed_count_raw:
        if printed_count_raw.isdigit():
            printed_count = int(printed_count_raw)
            summary.printed_count = printed_count
            summary.count_matches = summary.row_count == printed_count
            if not summary.count_matches:
                issues.append(
                    ValidationIssue(
                        code="COUNT_MISMATCH",
                        severity="error",
                        message_en=(
                            f"Row count ({summary.row_count}) does not match "
                            f"printed count ({printed_count})."
                        ),
                        message_bn=(
                            f"সারির সংখ্যা ({summary.row_count}) এবং "
                            f"মুদ্রিত জমির সংখ্যা ({printed_count}) মিলছে না।"
                        ),
                        field_key="num_lands_owned",
                    )
                )
        else:
            summary.count_matches = False
            issues.append(
                ValidationIssue(
                    code="UNPARSEABLE_PRINTED_COUNT",
                    severity="warning",
                    message_en="Printed Number of Lands Owned is not an integer.",
                    message_bn="মুদ্রিত জমির সংখ্যা পূর্ণসংখ্যা নয়। যাচাই করুন।",
                    field_key="num_lands_owned",
                )
            )

    # 6. Flag uncertain / conflict fields for review
    uncertain_keys = [
        k
        for k, fv in record.fields.items()
        if fv.status in (FieldStatus.UNCERTAIN, FieldStatus.CONFLICT)
    ]
    if uncertain_keys:
        issues.append(
            ValidationIssue(
                code="UNCERTAIN_FIELDS",
                severity="warning",
                message_en=f"{len(uncertain_keys)} field(s) marked uncertain/conflict require review.",
                message_bn=f"{len(uncertain_keys)}টি ঘর অনিশ্চিত/বিরোধপূর্ণ, যাচাই প্রয়োজন।",
            )
        )

    summary.issues = issues
    summary.review_required = any(i.severity in ("error", "warning") for i in issues)
    return summary
