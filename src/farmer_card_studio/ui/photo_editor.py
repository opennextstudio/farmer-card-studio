"""Interactive portrait editor with upload, rotate, zoom, drag-crop, reset, and remove."""

from __future__ import annotations

import io
from typing import Optional

from PIL import Image
from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from farmer_card_studio.i18n import tr
from farmer_card_studio.models import PhotoData


class _DraggableCropCanvas(QWidget):
    offset_changed = Signal(float, float)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(96, 118)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._photo = PhotoData()
        self._drag_start: Optional[QPointF] = None
        self._start_ox = 0.0
        self._start_oy = 0.0

    def set_photo(self, photo: PhotoData) -> None:
        self._photo = photo
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 8, 8)
        p.setClipPath(clip)
        p.fillRect(rect, QColor("#EBF5EE"))

        if self._photo.is_present():
            qimg = QImage.fromData(QByteArray(self._photo.image_bytes))
            if not qimg.isNull():
                if self._photo.rotation_deg % 360 != 0:
                    qimg = qimg.transformed(
                        QTransform().rotate(self._photo.rotation_deg % 360),
                        Qt.TransformationMode.SmoothTransformation,
                    )
                iw, ih = float(qimg.width()), float(qimg.height())
                rw, rh = rect.width(), rect.height()
                base = max(rw / max(1.0, iw), rh / max(1.0, ih))
                scale = base * max(0.5, min(3.0, self._photo.zoom))
                dw, dh = iw * scale, ih * scale
                cx = rect.center().x() + self._photo.offset_x * (rw * 0.45)
                cy = rect.center().y() + self._photo.offset_y * (rh * 0.45)
                p.drawImage(QRectF(cx - dw / 2, cy - dh / 2, dw, dh), qimg)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#A3C2AF"))
            hr = rect.width() * 0.22
            p.drawEllipse(QPointF(rect.center().x(), rect.height() * 0.36), hr, hr)
            sh = QPainterPath()
            sh.moveTo(rect.width() * 0.12, rect.bottom())
            sh.quadTo(rect.center().x(), rect.height() * 0.56, rect.width() * 0.88, rect.bottom())
            sh.closeSubpath()
            p.drawPath(sh)

        p.setClipping(False)
        p.setPen(QPen(QColor("#1E7A46"), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, 8, 8)
        p.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._photo.is_present() and event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = event.position()
            self._start_ox = self._photo.offset_x
            self._start_oy = self._photo.offset_y
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_start is not None:
            delta = event.position() - self._drag_start
            nx = max(-1.0, min(1.0, self._start_ox + delta.x() / max(1.0, self.width() * 0.45)))
            ny = max(-1.0, min(1.0, self._start_oy + delta.y() / max(1.0, self.height() * 0.45)))
            self._photo.offset_x = nx
            self._photo.offset_y = ny
            self.update()
            self.offset_changed.emit(nx, ny)

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._drag_start = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)


class PhotoEditorWidget(QWidget):
    photo_changed = Signal()

    def __init__(self, lang: str = "bn", parent=None) -> None:
        super().__init__(parent)
        self._lang = lang
        self._photo = PhotoData()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        self.canvas = _DraggableCropCanvas()
        self.canvas.offset_changed.connect(lambda _x, _y: self.photo_changed.emit())
        layout.addWidget(self.canvas)

        right = QVBoxLayout()
        right.setSpacing(6)

        grid = QGridLayout()
        grid.setSpacing(6)
        self.upload_btn = QPushButton(tr("photo_upload", lang))
        self.upload_btn.setObjectName("primaryBtn")
        self.upload_btn.clicked.connect(self._upload)
        self.rotate_btn = QPushButton(tr("photo_rotate", lang))
        self.rotate_btn.clicked.connect(self._rotate)
        self.reset_btn = QPushButton(tr("photo_reset", lang))
        self.reset_btn.clicked.connect(self._reset_transform)
        self.remove_btn = QPushButton(tr("photo_remove", lang))
        self.remove_btn.setObjectName("dangerBtn")
        self.remove_btn.clicked.connect(self._remove)

        grid.addWidget(self.upload_btn, 0, 0)
        grid.addWidget(self.rotate_btn, 0, 1)
        grid.addWidget(self.reset_btn, 1, 0)
        grid.addWidget(self.remove_btn, 1, 1)
        right.addLayout(grid)

        zoom_row = QHBoxLayout()
        self.zoom_lbl = QLabel(tr("photo_zoom", lang))
        self.zoom_lbl.setStyleSheet("font-size: 8.5pt; color: #365242;")
        zoom_row.addWidget(self.zoom_lbl)
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(60, 260)
        self.zoom_slider.setValue(100)
        self.zoom_slider.valueChanged.connect(self._on_zoom)
        zoom_row.addWidget(self.zoom_slider)
        right.addLayout(zoom_row)

        self.hint_lbl = QLabel(tr("photo_hint", lang))
        self.hint_lbl.setWordWrap(True)
        self.hint_lbl.setStyleSheet("font-size: 8pt; color: #4A6355;")
        right.addWidget(self.hint_lbl)
        right.addStretch()

        layout.addLayout(right, 1)

    def bind_photo(self, photo: PhotoData) -> None:
        self._photo = photo
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(int(round(photo.zoom * 100)))
        self.zoom_slider.blockSignals(False)
        self.canvas.set_photo(photo)

    def set_language(self, lang: str) -> None:
        self._lang = lang
        self.upload_btn.setText(tr("photo_upload", lang))
        self.rotate_btn.setText(tr("photo_rotate", lang))
        self.reset_btn.setText(tr("photo_reset", lang))
        self.remove_btn.setText(tr("photo_remove", lang))
        self.zoom_lbl.setText(tr("photo_zoom", lang))
        self.hint_lbl.setText(tr("photo_hint", lang))

    def _upload(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("photo_upload", self._lang),
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if not path:
            return
        with Image.open(path) as im:
            im = im.convert("RGB")
            # Cap oversized camera photos to keep memory crisp & fast
            im.thumbnail((1200, 1200))
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            self._photo.image_bytes = buf.getvalue()
        self._photo.source = "upload"
        self._photo.page = None
        self._photo.bbox = None
        self._photo.reset_transform()
        self.bind_photo(self._photo)
        self.photo_changed.emit()

    def _rotate(self) -> None:
        if not self._photo.is_present():
            return
        self._photo.rotation_deg = (self._photo.rotation_deg + 90) % 360
        self.canvas.update()
        self.photo_changed.emit()

    def _on_zoom(self, val: int) -> None:
        self._photo.zoom = val / 100.0
        self.canvas.update()
        self.photo_changed.emit()

    def _reset_transform(self) -> None:
        self._photo.reset_transform()
        self.bind_photo(self._photo)
        self.photo_changed.emit()

    def _remove(self) -> None:
        self._photo.clear()
        self.bind_photo(self._photo)
        self.photo_changed.emit()
