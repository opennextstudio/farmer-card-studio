"""Cancellable background extraction worker with generation guard against stale results."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal, Slot

from farmer_card_studio.ocr.extractor import ExtractionPipeline
from farmer_card_studio.temp_manager import TempSessionManager


class ExtractionWorker(QObject):
    """Runs PDF extraction off the UI thread with cooperative cancellation."""

    progress = Signal(int, int, int, str)  # generation, cur, total, message
    finished = Signal(int, object)  # generation, ExtractionResult

    def __init__(
        self,
        generation: int,
        pdf_path: str,
        local_lang: str,
        temp_mgr: TempSessionManager,
    ) -> None:
        super().__init__()
        self.generation = generation
        self.pdf_path = pdf_path
        self.local_lang = local_lang
        self.temp_mgr = temp_mgr
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    @Slot()
    def run(self) -> None:
        pipeline = ExtractionPipeline(temp_mgr=self.temp_mgr)
        result = pipeline.run(
            self.pdf_path,
            local_lang=self.local_lang,
            progress_cb=lambda cur, total, msg: self.progress.emit(
                self.generation, cur, total, msg
            ),
            is_cancelled=self._cancel_event.is_set,
        )
        self.finished.emit(self.generation, result)
