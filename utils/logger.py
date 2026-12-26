"""ثبت امن خطاهای فنی در لاگ داخلی بدون افشای رمز عبور یا اطلاعات اتصال."""
import logging
from logging.handlers import RotatingFileHandler
import os
import re
import sys

_URL_CRED_RE = re.compile(r"([a-zA-Z0-9_+]+://[^:/@\s]+:)([^@\s]+)(@)")


def sanitize_error_text(text: str) -> str:
    """حذف رمزهای احتمالی موجود در رشته‌های اتصال از متن خطا."""
    if not text:
        return ""
    return _URL_CRED_RE.sub(r"\1***\3", str(text))


def _log_dir() -> str:
    base = os.getenv("APPDATA")
    if not base:
        if getattr(sys, "frozen", False):
            base = os.path.dirname(sys.executable)
        else:
            base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    folder = os.path.join(base, "BKISO", "logs")
    os.makedirs(folder, exist_ok=True)
    return folder


class _RedactingFormatter(logging.Formatter):
    def format(self, record):
        rendered = super().format(record)
        return sanitize_error_text(rendered)


def get_logger(name: str = "bkiso") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    try:
        log_file = os.path.join(_log_dir(), "bkiso.log")
        handler = RotatingFileHandler(
            log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(
            _RedactingFormatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        logger.addHandler(handler)
    except OSError:
        logger.addHandler(logging.NullHandler())
    return logger


log = get_logger()
