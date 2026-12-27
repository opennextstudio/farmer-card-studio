# Offline Tessdata Packaging

This directory is intentionally kept free of large binaries in source control.
When packaging on Windows 11, `scripts/setup_windows.ps1` copies your locally
installed Tesseract language packs here:

- `eng.traineddata` (required)
- `ben.traineddata` (required for Bengali)
- `osd.traineddata` (recommended for auto-rotation)
- `hin.traineddata` (optional for Devanagari/Hindi)

No models are ever downloaded automatically at runtime.
Tesseract OCR and traineddata are licensed under Apache License 2.0.
