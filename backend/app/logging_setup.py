"""Logging with personal-data masking (PRD: personal data masked in logs)."""
from __future__ import annotations

import logging
import re
import sys

_NIK = re.compile(r"(?<!\d)(\d{4})\d{8}(\d{4})(?!\d)")  # 16-digit NIK
_PHONE = re.compile(r"(?<![\d+])(?:\+?62|0)8\d{2}[-\s]?\d{3,4}[-\s]?(\d{2,4})(?!\d)")
_EMAIL = re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
_ACCOUNT = re.compile(r"(?<![\d.,*])(\d{2})\d{6,12}(\d{2})(?![\d.,*])")  # 10-16 digit runs (bank accounts)
_BEARER = re.compile(r"(Bearer\s+)[A-Za-z0-9._-]+")


def mask_pii(text: str) -> str:
    if not text:
        return text
    text = _BEARER.sub(r"\1***", text)
    text = _NIK.sub(r"\1********\2", text)
    text = _PHONE.sub(lambda m: "08**-****-" + m.group(1)[-2:], text)
    text = _EMAIL.sub(r"\1***@\2", text)
    text = _ACCOUNT.sub(r"\1******\2", text)
    return text


class MaskingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return mask_pii(super().format(record))


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if any(isinstance(h.formatter, MaskingFormatter) for h in root.handlers):
        root.setLevel(level)
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(MaskingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.handlers = [handler]
    root.setLevel(level)
    for noisy in ("RapidOCR", "httpx", "urllib3", "botocore", "multipart"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
