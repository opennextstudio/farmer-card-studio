"""Bilingual (Bengali / English) UI strings and card labels."""

from __future__ import annotations

from typing import Dict

STRINGS: Dict[str, Dict[str, str]] = {
    "app_title": {
        "en": "Farmer Card Studio",
        "bn": "ফার্মার কার্ড স্টুডিও",
    },
    "app_subtitle": {
        "en": "Offline Personal-Use Card Preparation • OpenNext Studio",
        "bn": "অফলাইন ব্যক্তিগত ব্যবহারের কার্ড প্রস্তুতি • ওপেননেক্সট স্টুডিও",
    },
    "offline_badge": {
        "en": "OFFLINE • NO UPLOAD",
        "bn": "অফলাইন • কোনো আপলোড নেই",
    },
    "disclaimer_card": {
        "en": "For personal use only • Not a government ID card",
        "bn": "ব্যক্তিগত ব্যবহারের জন্য • সরকারি পরিচয়পত্র নয়",
    },
    "browse_title": {
        "en": "Drop Farmer Registration Receipt PDF here",
        "bn": "এখানে কৃষক নিবন্ধন রসিদ PDF ড্র্যাগ ও ড্রপ করুন",
    },
    "browse_hint": {
        "en": "or click Browse • Processed locally in memory • No files uploaded",
        "bn": "অথবা ব্রাউজ করুন • সম্পূর্ণ লোকাল প্রসেসিং • কোনো ফাইল আপলোড হয় না",
    },
    "browse_btn": {
        "en": "Browse PDF",
        "bn": "PDF নির্বাচন করুন",
    },
    "cancel_btn": {
        "en": "Cancel",
        "bn": "বাতিল",
    },
    "reextract_btn": {
        "en": "Re-extract",
        "bn": "পুনরায় এক্সট্র্যাক্ট",
    },
    "undo_btn": {
        "en": "Undo",
        "bn": "পূর্বাবস্থা (Undo)",
    },
    "clear_btn": {
        "en": "Clear Form",
        "bn": "ফর্ম পরিষ্কার",
    },
    "source_viewer_btn": {
        "en": "Source / Annexure",
        "bn": "মূল পৃষ্ঠা / সংযোজনী",
    },
    "setup_check_btn": {
        "en": "Setup Check",
        "bn": "সেটআপ যাচাই",
    },
    "lang_toggle": {
        "en": "বাংলা",
        "bn": "English",
    },
    "local_ocr_lang": {
        "en": "Local Script OCR",
        "bn": "স্থানীয় ভাষা OCR",
    },
    "status_ready": {
        "en": "Ready. You may load a receipt PDF or type manually.",
        "bn": "প্রস্তুত। রসিদ PDF খুলুন অথবা সরাসরি হাতে তথ্য লিখুন।",
    },
    "status_processing": {
        "en": "Processing page {cur} of {total}...",
        "bn": "পৃষ্ঠা {cur}/{total} প্রসেস হচ্ছে...",
    },
    "status_cancelled": {
        "en": "Extraction cancelled. Temporary files cleared.",
        "bn": "এক্সট্র্যাকশন বাতিল করা হয়েছে। অস্থায়ী ফাইল মুছে ফেলা হয়েছে।",
    },
    "status_done": {
        "en": "Extraction finished in {sec:.1f}s. Review highlighted fields before printing.",
        "bn": "এক্সট্র্যাকশন সম্পন্ন ({sec:.1f} সে.)। প্রিন্টের আগে চিহ্নিত ঘরগুলো যাচাই করুন।",
    },
    "badge_extracted": {
        "en": "Extracted",
        "bn": "পঠিত",
    },
    "badge_missing": {
        "en": "Missing",
        "bn": "খালি",
    },
    "badge_uncertain": {
        "en": "Check",
        "bn": "যাচাই করুন",
    },
    "badge_manual": {
        "en": "Manual",
        "bn": "হাতে লেখা",
    },
    "badge_conflict": {
        "en": "Conflict",
        "bn": "অমিল",
    },
    # Form sections
    "sec_ids": {
        "en": "Enrollment & Farmer ID",
        "bn": "এনরোলমেন্ট ও ফার্মার আইডি",
    },
    "sec_photo": {
        "en": "Farmer Photograph",
        "bn": "কৃষকের ছবি",
    },
    "sec_details": {
        "en": "Farmer Details",
        "bn": "কৃষকের বিবরণ",
    },
    "sec_contact": {
        "en": "Contact & Residence",
        "bn": "যোগাযোগ ও ঠিকানা",
    },
    "sec_totals": {
        "en": "Printed Totals & Cross-Check",
        "bn": "মুদ্রিত মোট ও যাচাই",
    },
    "sec_land": {
        "en": "Land Details (12 Source Columns)",
        "bn": "জমির বিবরণ (১২টি মূল কলাম)",
    },
    # Field labels
    "enrollment_number": {
        "en": "Enrollment Number",
        "bn": "এনরোলমেন্ট নম্বর",
    },
    "farmer_id": {
        "en": "Farmer ID",
        "bn": "ফার্মার আইডি",
    },
    "farmer_name_en": {
        "en": "Farmer Name (English)",
        "bn": "কৃষকের নাম (ইংরেজি)",
    },
    "farmer_name_local": {
        "en": "Farmer Name (Local Language)",
        "bn": "কৃষকের নাম (বাংলা/স্থানীয়)",
    },
    "gender": {
        "en": "Gender",
        "bn": "লিঙ্গ",
    },
    "caste_category": {
        "en": "Caste Category (Form only)",
        "bn": "জাতিগত শ্রেণি (শুধু ফর্মে)",
    },
    "dob": {
        "en": "Date of Birth (DD/MM/YYYY)",
        "bn": "জন্মতারিখ (দিন/মাস/বছর)",
    },
    "printed_age": {
        "en": "Printed Age (Form only)",
        "bn": "মুদ্রিত বয়স (শুধু ফর্মে)",
    },
    "identifier_name_en": {
        "en": "Identifier Name (English)",
        "bn": "অভিভাবক/শনাক্তকারীর নাম (ইংরেজি)",
    },
    "identifier_name_local": {
        "en": "Identifier Name (Local Language)",
        "bn": "অভিভাবক/শনাক্তকারীর নাম (স্থানীয়)",
    },
    "relationship": {
        "en": "Relationship (Optional)",
        "bn": "সম্পর্ক (ঐচ্ছিক)",
    },
    "mobile": {
        "en": "Mobile Number",
        "bn": "মোবাইল নম্বর",
    },
    "email": {
        "en": "Email Address (Form only)",
        "bn": "ইমেইল (শুধু ফর্মে)",
    },
    "address_en": {
        "en": "Address (English)",
        "bn": "ঠিকানা (ইংরেজি)",
    },
    "address_local": {
        "en": "Address (Local Language)",
        "bn": "ঠিকানা (বাংলা/স্থানীয়)",
    },
    "farmer_type": {
        "en": "Farmer Type (Form only)",
        "bn": "কৃষকের ধরন (শুধু ফর্মে)",
    },
    "occupations": {
        "en": "Occupations (Form only)",
        "bn": "পেশা (শুধু ফর্মে)",
    },
    "aadhaar_last4": {
        "en": "Aadhaar Last 4 Digits (Optional, hidden by default)",
        "bn": "আধারের শেষ ৪ সংখ্যা (ঐচ্ছিক, ডিফল্টে লুকানো)",
    },
    "total_land_area_ha": {
        "en": "Printed Total Land Area (ha)",
        "bn": "মুদ্রিত মোট জমি (হেক্টর)",
    },
    "num_lands_owned": {
        "en": "Printed Number of Lands",
        "bn": "মুদ্রিত জমির সংখ্যা",
    },
    "annexure_date": {
        "en": "Page 2 Annexure Date",
        "bn": "পৃষ্ঠা ২ সংযোজনীর তারিখ",
    },
    "annexure_farmer_name": {
        "en": "Page 2 Annexure Farmer Name",
        "bn": "পৃষ্ঠা ২ সংযোজনীর কৃষকের নাম",
    },
    # Relationship options
    "rel_unspecified": {"en": "Unspecified", "bn": "অনির্দিষ্ট"},
    "rel_so": {"en": "S/O", "bn": "পুত্র (S/O)"},
    "rel_do": {"en": "D/O", "bn": "কন্যা (D/O)"},
    "rel_wo": {"en": "W/O", "bn": "স্ত্রী (W/O)"},
    "rel_co": {"en": "C/O", "bn": "যত্নে (C/O)"},
    # Photo buttons
    "photo_upload": {"en": "Upload / Replace", "bn": "আপলোড / পরিবর্তন"},
    "photo_rotate": {"en": "Rotate 90°", "bn": "ঘোরান ৯০°"},
    "photo_reset": {"en": "Reset", "bn": "রিসেট"},
    "photo_remove": {"en": "Remove", "bn": "মুছুন"},
    "photo_zoom": {"en": "Zoom", "bn": "জুম"},
    "photo_hint": {
        "en": "Drag photo to adjust crop • Keep face & chin clear",
        "bn": "ছবি টেনে ক্রপ ঠিক করুন • মুখ ও থুতনি যেন কাটা না পড়ে",
    },
    # Table buttons
    "tbl_add": {"en": "+ Add Row", "bn": "+ সারি যোগ"},
    "tbl_delete": {"en": "Delete Row", "bn": "সারি মুছুন"},
    "tbl_up": {"en": "Move Up", "bn": "উপরে নিন"},
    "tbl_down": {"en": "Move Down", "bn": "নিচে নিন"},
    "tbl_expand": {"en": "Full Table Editor", "bn": "পূর্ণ টেবিল এডিটর"},
    # Preview & Export
    "preview_title": {"en": "Live Card Preview", "bn": "লাইভ কার্ড প্রিভিউ"},
    "side_front": {"en": "Front", "bn": "সামনের দিক"},
    "side_back": {"en": "Back", "bn": "পেছনের দিক"},
    "side_both": {"en": "Both", "bn": "উভয় দিক"},
    "card_lang_label": {"en": "Card Language:", "bn": "কার্ডের ভাষা:"},
    "mask_mobile_cb": {"en": "Mask mobile on card", "bn": "কার্ডে মোবাইল আংশিক ঢাকুন"},
    "include_qr_cb": {"en": "QR (Farmer ID only)", "bn": "QR (শুধু ফার্মার আইডি)"},
    "show_aadhaar_cb": {"en": "Show masked Aadhaar last-4", "bn": "আধারের শেষ ৪ সংখ্যা দেখান"},
    "review_confirmed_cb": {
        "en": "I verified Farmer ID, names, photo & land totals",
        "bn": "আমি আইডি, নাম, ছবি ও জমির যোগফল যাচাই করেছি",
    },
    "save_pdf_btn": {"en": "Save PDF...", "bn": "PDF সেভ..."},
    "save_img_btn": {"en": "Save PNG/JPEG...", "bn": "PNG/JPEG সেভ..."},
    "print_btn": {"en": "Print Card...", "bn": "কার্ড প্রিন্ট..."},
    "dpi_label": {"en": "DPI:", "bn": "DPI:"},
    "size_label": {"en": "Size (mm):", "bn": "মাপ (মিমি):"},
    # Confirmations
    "discard_title": {"en": "Discard Unsaved Changes?", "bn": "অসংরক্ষিত পরিবর্তন বাদ দেবেন?"},
    "discard_msg": {
        "en": "Current form changes will be lost and the previous customer data will be cleared.",
        "bn": "বর্তমান ফর্মের পরিবর্তনগুলো মুছে যাবে এবং আগের গ্রাহকের তথ্য পরিষ্কার হবে।",
    },
    "qr_review_title": {"en": "Review Required Before QR", "bn": "QR চালুর আগে যাচাই প্রয়োজন"},
    "qr_review_msg": {
        "en": "Confirm the Farmer ID and tick the review checkbox before enabling the optional QR code.",
        "bn": "QR চালু করার আগে সঠিক ফার্মার আইডি নিশ্চিত করে যাচাই বক্সে টিক দিন।",
    },
    "overwrite_title": {"en": "File Exists", "bn": "ফাইলটি ইতিমধ্যে আছে"},
    "overwrite_msg": {
        "en": "Replace existing file?\n{path}",
        "bn": "আগের ফাইলটি প্রতিস্থাপন করবেন?\n{path}",
    },
    # Card strings
    "card_title": {
        "en": "FARMER CARD",
        "bn": "কৃষক কার্ড",
    },
    "card_subtitle": {
        "en": "Personal Reference Card",
        "bn": "ব্যক্তিগত রেফারেন্স কার্ড",
    },
    "card_name": {"en": "Name", "bn": "নাম"},
    "card_identifier": {"en": "Identifier", "bn": "অভিভাবক"},
    "card_dob": {"en": "DOB", "bn": "জন্মতারিখ"},
    "card_gender": {"en": "Gender", "bn": "লিঙ্গ"},
    "card_mobile": {"en": "Mobile", "bn": "মোবাইল"},
    "card_aadhaar": {"en": "Aadhaar", "bn": "আধার"},
    "card_farmer_id": {"en": "FARMER ID", "bn": "ফার্মার আইডি"},
    "card_qr_caption": {"en": "Farmer ID only", "bn": "শুধু ফার্মার আইডি"},
    "card_address": {"en": "Address", "bn": "ঠিকানা"},
    "card_plot_count": {"en": "Plots", "bn": "প্লট সংখ্যা"},
    "card_total_assigned": {"en": "Assigned Total (ha)", "bn": "মোট বরাদ্দ জমি (হেক্টর)"},
    "card_continuation": {"en": "Continuation Sheet", "bn": "অতিরিক্ত জমির তালিকা"},
}


def tr(key: str, lang: str = "en", **kwargs) -> str:
    entry = STRINGS.get(key)
    if not entry:
        return key
    text = entry.get(lang) or entry.get("en") or key
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, ValueError):
            return text
    return text
