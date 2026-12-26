r"""پیکربندی اتصال به دیتابیس (هماهنگ با ساختار ITServiceLog و کاملاً مستقل).

ترتیب جست‌وجوی فایل پیکربندی:
  1. متغیر محیطی BKISO_CONFIG
  2. کنار فایل اجرایی: <exe_dir>\config.json
  3. %PROGRAMDATA%\BKISO\config.json
  4. ریشه پروژه: <project>\config.json
"""
import json
import os
import sys

from utils.logger import log

_CACHE = None
APP_DIR_NAME = "BKISO"


def _exe_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def config_candidates() -> list[str]:
    paths = []
    env = os.getenv("BKISO_CONFIG")
    if env:
        paths.append(env)
    paths.append(os.path.join(_exe_dir(), "config.json"))
    program_data = os.getenv("PROGRAMDATA")
    if program_data:
        paths.append(os.path.join(program_data, APP_DIR_NAME, "config.json"))
    paths.append(
        os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "config.json",
        )
    )
    return paths


def load_config(force: bool = False) -> dict:
    global _CACHE
    if _CACHE is not None and not force:
        return _CACHE
    data = {}
    for path in config_candidates():
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    data = json.load(f) or {}
                data["_source"] = path
                break
            except Exception as exc:
                log.warning("Failed to read config %s: %s", path, exc)
    _CACHE = data
    return data


def local_sqlite_path() -> str:
    app_data = os.getenv("APPDATA") or _exe_dir()
    db_dir = os.path.join(app_data, APP_DIR_NAME)
    os.makedirs(db_dir, exist_ok=True)
    return os.path.join(db_dir, "bkiso_local.sqlite")


def database_url() -> str:
    url = os.getenv("BKISO_DB") or load_config().get("db_url")
    if url:
        return url.strip()
    return "sqlite:///" + local_sqlite_path().replace("\\", "/")


def is_sqlite() -> bool:
    return database_url().startswith("sqlite")


def is_configured() -> bool:
    return bool(os.getenv("BKISO_DB") or load_config().get("db_url"))
