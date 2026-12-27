"""Synthetic unit tests for validation, Decimal math, conflicts, and table parsing."""

from __future__ import annotations

from farmer_card_studio.models import FarmerRecord, FieldStatus, LandRow
from farmer_card_studio.ocr.table_parser import recombine_wrapped_text, split_area_pair
from farmer_card_studio.validation import format_decimal_6, parse_decimal_strict, validate_record


def _make_row(sno: str, ss: str, tot_ha: str, tot_ac: str, asg_ha: str, asg_ac: str, **extra) -> LandRow:
    row = LandRow()
    row.set_value("state", extra.get("state", "WEST BENGAL"))
    row.set_value("district", extra.get("district", "SYNTHETIC DIST"))
    row.set_value("sub_district", extra.get("sub_district", "SYNTHETIC BLOCK"))
    row.set_value("village", extra.get("village", "Demo Village (D)"))
    row.set_value("survey_no", sno)
    row.set_value("sub_survey_no", ss)
    row.set_value("owner_name", extra.get("owner_name", "কল্পিত কৃষক"))
    row.set_value("identifier_name_type", extra.get("identifier", "কল্পিত অভিভাবক"))
    row.set_value("owner_type", "Single")
    row.set_value("owner_share_type", "Whole Share")
    row.set_value("total_area_ha", tot_ha)
    row.set_value("total_area_acre", tot_ac)
    row.set_value("assigned_area_ha", asg_ha)
    row.set_value("assigned_area_acre", asg_ac)
    return row


def test_decimal_strict_never_converts_star_to_zero():
    assert parse_decimal_strict("*") is None
    assert parse_decimal_strict("") is None
    assert parse_decimal_strict("-") is None
    assert str(parse_decimal_strict("0.098558")) == "0.098558"
    assert format_decimal_6(parse_decimal_strict("0.1")) == "0.100000"


def test_wrap_recombination_and_area_splitting():
    assert recombine_wrapped_text("JALPAIG\nURI") == "JALPAIGURI"
    assert recombine_wrapped_text("BANARH\nAT") == "BANARHAT"
    assert recombine_wrapped_text("WEST\nBENGAL") == "WEST BENGAL"
    assert recombine_wrapped_text("Madhya\nShalbari\n( D )") == "Madhya Shalbari (D)"
    assert split_area_pair("0.123456,\n0.305067,") == ("0.123456", "0.305067")
    assert split_area_pair("0.005000, 0.012355,") == ("0.005000", "0.012355")


def test_validation_exact_sum_and_one_digit_mismatch():
    rec = FarmerRecord()
    rec.set_manual("farmer_id", "90000000001")
    rec.set_manual("farmer_name_en", "Demo Farmer")
    rec.set_manual("annexure_farmer_name", "Demo Farmer")
    rec.set_manual("dob", "02/03/1980")
    rec.set_manual("annexure_date", "10/10/2026")
    rec.set_manual("total_land_area_ha", "0.337323")
    rec.set_manual("num_lands_owned", "3")
    rec.land_rows = [
        _make_row("101", "*", "0.153781", "0.380001", "0.098558", "0.243543"),
        _make_row("102", "*", "0.182109", "0.450001", "0.182109", "0.450001"),
        _make_row("103", "*", "0.279233", "0.689999", "0.056656", "0.140001"),
    ]
    ok = validate_record(rec)
    assert ok.total_matches is True
    assert ok.count_matches is True
    assert ok.assigned_sum_ha == "0.337323"
    assert not ok.has_errors()

    # Changing a single digit MUST trigger mismatch (never overwrite printed total)
    rec.land_rows[0].set_value("assigned_area_ha", "0.098559", manual=True)
    bad = validate_record(rec)
    assert bad.total_matches is False
    assert bad.printed_total_ha == "0.337323"
    assert any(i.code == "TOTAL_MISMATCH" for i in bad.issues)


def test_validation_detects_name_conflict_and_id_substitution():
    rec = FarmerRecord()
    rec.set_manual("enrollment_number", "12345678901")
    rec.set_manual("farmer_id", "12345678901")  # same as enrollment -> error
    rec.set_manual("farmer_name_en", "Alpha Beta")
    rec.set_manual("annexure_farmer_name", "Gamma Delta")  # conflict!
    val = validate_record(rec)
    codes = {i.code for i in val.issues}
    assert "ID_EQUALS_ENROLLMENT" in codes
    assert "NAME_CONFLICT" in codes
    assert val.farmer_id_valid is False


def test_zero_rows_and_identical_rows_preserved():
    rec = FarmerRecord()
    rec.set_manual("farmer_id", "90000000002")
    rec.set_manual("num_lands_owned", "0")
    assert validate_record(rec).row_count == 0

    dup = _make_row("50", "*", "0.100000", "0.247105", "0.100000", "0.247105")
    rec.land_rows = [dup.clone(), dup.clone()]
    rec.set_manual("num_lands_owned", "2")
    rec.set_manual("total_land_area_ha", "0.200000")
    val = validate_record(rec)
    assert val.row_count == 2
    assert val.count_matches is True
    assert val.total_matches is True
