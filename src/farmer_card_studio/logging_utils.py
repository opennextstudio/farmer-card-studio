"""Privacy-safe logging helpers.

No farmer personal data, field values, file names, or OCR text may ever be
written to logs. Only operational events, numeric counts, durations, error
classes, and status codes are emitted.
"""

from __future__ import annotations

import logging
import sys
from typing import Optional

_LOGGER_NAME = "farmer_card_studio"


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure a console-only, PII-free logger."""
    logger = logging.getLogger(_LOGGER_NAME)
    if logger.handlers:
        logger.setLevel(level)
        return logger

    handler = logging.StreamHandler(sys.stderr)
    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    return logger


def get_logger(name: Optional[str] = None) -> logging.Logger:
    base = logging.getLogger(_LOGGER_NAME)
    if not base.handlers:
        configure_logging()
    return base if not name else base.getChild(name)
