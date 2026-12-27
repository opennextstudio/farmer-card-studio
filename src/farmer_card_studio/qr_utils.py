"""Offline QR matrix builder encoding ONLY confirmed Farmer ID plain text."""

from __future__ import annotations

from typing import List, Optional

import qrcode
from qrcode.constants import ERROR_CORRECT_M


def build_farmer_id_qr_matrix(farmer_id: str) -> Optional[List[List[bool]]]:
    """Generate a local QR code matrix for plain-text Farmer ID only.

    Never adds URLs, personal details, Aadhaar, mobile, or external references.
    """
    clean = (farmer_id or "").strip()
    if not clean:
        return None
    qr = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECT_M,
        box_size=1,
        border=2,
    )
    qr.add_data(clean)
    qr.make(fit=True)
    return qr.get_matrix()
