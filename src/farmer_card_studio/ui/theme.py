"""White, soft mint, and dark green cyber-cafe theme stylesheet."""

from __future__ import annotations

STYLESHEET = """
QMainWindow, QWidget#rootWidget {
    background-color: #F4FAF6;
    color: #15251C;
    font-family: "Noto Sans", "Noto Sans Bengali", "Noto Sans Devanagari", sans-serif;
    font-size: 10pt;
}

QFrame#cardPanel, QFrame#headerBar, QGroupBox {
    background-color: #FFFFFF;
    border: 1px solid #CBE3D4;
    border-radius: 10px;
}

QFrame#headerBar {
    border-radius: 0px;
    border-left: none;
    border-right: none;
    border-top: none;
    border-bottom: 2px solid #1E7A46;
}

QGroupBox {
    font-weight: bold;
    color: #145A32;
    margin-top: 10px;
    padding: 12px 10px 10px 10px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    background-color: #FFFFFF;
    color: #145A32;
}

QLabel#appTitle {
    font-size: 14pt;
    font-weight: bold;
    color: #145A32;
}
QLabel#appSubtitle {
    font-size: 8.5pt;
    color: #4A6355;
}
QLabel#offlineBadge {
    background-color: #E3F4EA;
    color: #145A32;
    border: 1px solid #8CC6A3;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 8.5pt;
    font-weight: bold;
}
QLabel#disclaimerBanner {
    background-color: #145A32;
    color: #FFFFFF;
    padding: 3px 8px;
    font-size: 8.5pt;
    font-weight: bold;
}

QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QPlainTextEdit {
    background-color: #FFFFFF;
    border: 1px solid #B7D4C2;
    border-radius: 6px;
    padding: 5px 8px;
    color: #15251C;
    selection-background-color: #1E7A46;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QPlainTextEdit:focus {
    border: 2px solid #1E7A46;
    background-color: #FBFEFC;
}
QLineEdit[fieldStatus="uncertain"] {
    border: 1.5px solid #D97706;
    background-color: #FFFBEB;
}
QLineEdit[fieldStatus="conflict"] {
    border: 1.5px solid #B42318;
    background-color: #FEF3F2;
}
QLineEdit[fieldStatus="missing"] {
    border: 1px dashed #9EB6A7;
}
QLineEdit[fieldStatus="manual"] {
    border: 1.5px solid #1D4ED8;
    background-color: #EFF6FF;
}

QPushButton {
    background-color: #FFFFFF;
    border: 1px solid #1E7A46;
    border-radius: 6px;
    padding: 6px 12px;
    color: #145A32;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #E8F5ED;
}
QPushButton:pressed {
    background-color: #D2ECDC;
}
QPushButton:disabled {
    background-color: #F0F4F1;
    border-color: #C7D4CC;
    color: #829489;
}

QPushButton#primaryBtn {
    background-color: #1E7A46;
    color: #FFFFFF;
    border: 1px solid #145A32;
}
QPushButton#primaryBtn:hover {
    background-color: #145A32;
}
QPushButton#dangerBtn {
    color: #B42318;
    border-color: #D92D20;
    background-color: #FFFFFF;
}
QPushButton#dangerBtn:hover {
    background-color: #FEF3F2;
}

QFrame#dropZone {
    background-color: #F4FBF6;
    border: 2px dashed #2EA05F;
    border-radius: 10px;
}
QFrame#dropZone[dragActive="true"] {
    background-color: #DFF5E7;
    border: 2px solid #145A32;
}

QLabel#statusBadge[status="extracted"] {
    background-color: #DCFCE7; color: #166534; border: 1px solid #86EFAC;
    border-radius: 4px; padding: 1px 6px; font-size: 7.5pt; font-weight: bold;
}
QLabel#statusBadge[status="missing"] {
    background-color: #F1F5F9; color: #475569; border: 1px solid #CBD5E1;
    border-radius: 4px; padding: 1px 6px; font-size: 7.5pt; font-weight: bold;
}
QLabel#statusBadge[status="uncertain"] {
    background-color: #FEF3C7; color: #92400E; border: 1px solid #FCD34D;
    border-radius: 4px; padding: 1px 6px; font-size: 7.5pt; font-weight: bold;
}
QLabel#statusBadge[status="manual"] {
    background-color: #DBEAFE; color: #1E40AF; border: 1px solid #93C5FD;
    border-radius: 4px; padding: 1px 6px; font-size: 7.5pt; font-weight: bold;
}
QLabel#statusBadge[status="conflict"] {
    background-color: #FEE2E2; color: #991B1B; border: 1px solid #FCA5A5;
    border-radius: 4px; padding: 1px 6px; font-size: 7.5pt; font-weight: bold;
}

QTableWidget {
    background-color: #FFFFFF;
    gridline-color: #D2E5D9;
    border: 1px solid #B7D4C2;
    border-radius: 6px;
    selection-background-color: #D9F2E2;
    selection-color: #15251C;
}
QHeaderView::section {
    background-color: #1E7A46;
    color: #FFFFFF;
    padding: 5px;
    border: none;
    border-right: 1px solid #35915C;
    font-weight: bold;
    font-size: 8.5pt;
}

QScrollArea {
    border: none;
    background: transparent;
}
QScrollBar:vertical {
    background: #EDF5F0;
    width: 10px;
    border-radius: 5px;
}
QScrollBar::handle:vertical {
    background: #9CC5AC;
    min-height: 24px;
    border-radius: 5px;
}
QScrollBar::handle:vertical:hover {
    background: #1E7A46;
}

QProgressBar {
    border: 1px solid #A9D5B9;
    border-radius: 5px;
    text-align: center;
    background-color: #ECF7F0;
    color: #145A32;
    font-weight: bold;
}
QProgressBar::chunk {
    background-color: #2EA05F;
    border-radius: 4px;
}
"""
