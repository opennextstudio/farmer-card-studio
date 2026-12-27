# Farmer Card Studio — OpenNext Studio

Offline desktop application for preparing personal-use green-and-white Farmer Card prints from registration receipt PDFs (designed for Windows 11 cyber cafes).

- **100% Local & Private:** No paid AI, no external OCR, no uploads, history disabled by default, temp files wiped on cancel/error/exit.
- **Bengali + English UI & Card Shaping:** Bundled licensed Noto Sans, Noto Sans Bengali, and Noto Sans Devanagari fonts rendered via Qt/HarfBuzz.
- **Strict Verification:** Decimal land-area reconciliation, page-1 vs page-2 name cross-check, field-level provenance badges, clickable source crop viewer with manual drag-to-OCR, and review-gated optional QR (plain Farmer ID only).
- **Exact Physical Sizing:** Single `QPainter` drawing routine for preview, `QPdfWriter`, `QImage` (300/600 DPI; `1011 × 638 px` at 300 DPI for `85.60 × 53.98 mm`), and `QPrinter` with Epson L8050 alignment test sheet and automatic continuation sheets.

See [docs/QUICK_START_BN.md](docs/QUICK_START_BN.md) for the Bengali operator quick-start guide.

## Windows 11 Setup & Build
```powershell
.\scripts\setup_windows.ps1
.\scripts\run_windows.ps1
.\scripts\build_windows.ps1
```

## Development & Tests
```bash
PYTHONPATH=src .venv/bin/pytest -q
```
