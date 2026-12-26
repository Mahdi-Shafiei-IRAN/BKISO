r"""انتشار نسخه جدید نصاب در جدول ایزوله bkiso.bk_app_releases."""
import argparse
import getpass
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from sqlalchemy import create_engine  # noqa: E402
from database import config  # noqa: E402
from services import update_service  # noqa: E402


def _db_url(arg):
    if arg:
        return arg
    deploy = os.path.join(ROOT, "deploy.json")
    if os.path.exists(deploy):
        with open(deploy, encoding="utf-8-sig") as f:
            url = (json.load(f) or {}).get("db_url")
        if url:
            return url
    if config.is_configured():
        return config.database_url()
    sys.exit("آدرس دیتابیس یافت نشد (--db یا deploy.json).")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="انتشار نسخه جدید BKISO")
    parser.add_argument("--version")
    parser.add_argument("--installer")
    parser.add_argument("--notes", default="")
    parser.add_argument("--prompt-notes", action="store_true")
    parser.add_argument("--db")
    args = parser.parse_args()

    version = args.version
    if not version:
        with open(os.path.join(ROOT, "version.txt"), encoding="utf-8-sig") as f:
            version = f.read().strip()
    installer = args.installer or os.path.join(ROOT, "release", f"BKISO-Setup-{version}.exe")
    if not os.path.exists(installer):
        sys.exit(f"فایل نصبی پیدا نشد: {installer}")

    if args.prompt_notes:
        args.notes = input("توضیحات نسخه برای کاربران (اختیاری): ")
    engine = create_engine(_db_url(args.db), future=True)
    if engine.dialect.name == "sqlite":
        engine.update_execution_options(schema_translate_map={update_service.SCHEMA_NAME: None})
    try:
        size = update_service.publish(
            engine,
            installer,
            version,
            args.notes.strip(),
            published_by=getpass.getuser(),
        )
    finally:
        engine.dispose()
    print(f"نسخه {version} منتشر شد ({size / 1024 / 1024:.1f} MB).")


if __name__ == "__main__":
    main()
