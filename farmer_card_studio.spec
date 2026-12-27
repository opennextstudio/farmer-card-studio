# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Farmer Card Studio (Windows 11 onedir distribution).

Includes bundled licensed Noto fonts, license notices, and optional local
Tesseract binaries / tessdata when placed under tools/tesseract or assets/tessdata.
Never embeds any sample customer receipts or personal data.
"""

from pathlib import Path
import sys

block_cipher = None
ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "assets" / "fonts"), "assets/fonts"),
    (str(ROOT / "assets" / "licenses"), "assets/licenses"),
    (str(ROOT / "docs"), "docs"),
]

# Bundle local tessdata packs if present offline
tessdata_dir = ROOT / "assets" / "tessdata"
if tessdata_dir.is_dir() and any(tessdata_dir.glob("*.traineddata")):
    datas.append((str(tessdata_dir), "assets/tessdata"))

# Bundle local portable Tesseract folder on Windows if provided by operator build
tesseract_dir = ROOT / "tools" / "tesseract"
if tesseract_dir.is_dir() and (tesseract_dir / "tesseract.exe").is_file():
    datas.append((str(tesseract_dir), "tesseract"))

hiddenimports = [
    "PIL._tkinter_finder",
    "qrcode",
    "pdfplumber",
    "pypdfium2",
    "cv2",
]

a = Analysis(
    [str(ROOT / "src" / "farmer_card_studio" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "IPython", "pytest"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FarmerCardStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="FarmerCardStudio",
)
