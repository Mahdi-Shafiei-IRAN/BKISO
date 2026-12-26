r"""پشتیبان‌گیری خودکار فقط از جداول اسکیمای bkiso (کاملاً مستقل از ITServiceLog)."""
from datetime import datetime
import os
import re
import sys

from sqlalchemy import create_engine, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from database import config
from database.models import Base, SCHEMA_NAME
from utils import jalali

DEFAULT_DIR = r"D:\Backups\BKISO"
DEFAULT_KEEP = 5
INSERT_BATCH = 200
_NAME_RE = re.compile(r"^BKISO_\d{4}-\d{2}-\d{2}\.sql$")
_END = "COMMIT;\n"


def backup_filename(day) -> str:
    return f"BKISO_{jalali.fmt(day, '-')}.sql"


def _pg_dialect():
    pg = postgresql.dialect()
    pg._backslash_escapes = False
    return pg


def _sql(stmt, pg) -> str:
    return str(stmt.compile(dialect=pg, compile_kwargs={"literal_binds": True})).strip() + ";\n"


def dump_bkiso_schema(source_url: str, dest_path: str, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now()
    pg = _pg_dialect()
    tables = Base.metadata.sorted_tables
    counts: dict[str, int] = {}
    eng_kwargs = {"future": True}
    if source_url.startswith("sqlite"):
        eng_kwargs["execution_options"] = {"schema_translate_map": {SCHEMA_NAME: None}}
    src = create_engine(source_url, **eng_kwargs)
    try:
        with src.connect() as conn, open(dest_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(
                f"-- BKISO Backup {jalali.fmt(now)} {now:%H:%M}\n"
                "SET client_encoding = 'UTF8';\n"
                "SET standard_conforming_strings = on;\n"
                "BEGIN;\n"
                f"CREATE SCHEMA IF NOT EXISTS {SCHEMA_NAME};\n\n"
            )
            for table in tables:
                f.write(_sql(CreateTable(table), pg))
                for index in sorted(table.indexes, key=lambda i: i.name):
                    f.write(_sql(CreateIndex(index), pg))
                f.write("\n")
            for table in tables:
                query = select(table).order_by(*table.primary_key.columns)
                rows = [dict(r._mapping) for r in conn.execute(query)]
                counts[table.name] = len(rows)
                for i in range(0, len(rows), INSERT_BATCH):
                    f.write(_sql(table.insert().values(rows[i : i + INSERT_BATCH]), pg))
                if "id" in table.c:
                    fq = f"{SCHEMA_NAME}.{table.name}"
                    f.write(
                        f"SELECT setval(pg_get_serial_sequence('{fq}', 'id'), "
                        f"COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM {fq};\n"
                    )
            f.write("\n" + _END)
    finally:
        src.dispose()
    return counts


def run_cli(argv: list[str]) -> int:
    args = [a for a in argv if a != "--backup"]
    keep = DEFAULT_KEEP
    if "--keep" in args:
        idx = args.index("--keep")
        keep = int(args[idx + 1])
        del args[idx : idx + 2]
    target_dir = args[0] if args else DEFAULT_DIR
    if not config.is_configured():
        return 2
    os.makedirs(target_dir, exist_ok=True)
    now = datetime.now()
    final = os.path.join(target_dir, backup_filename(now))
    partial = final + ".partial"
    try:
        dump_bkiso_schema(config.database_url(), partial, now)
        os.replace(partial, final)
        files = sorted(f for f in os.listdir(target_dir) if _NAME_RE.match(f))
        for old in (files[:-keep] if keep > 0 else []):
            os.remove(os.path.join(target_dir, old))
        return 0
    except Exception:
        if os.path.exists(partial):
            os.remove(partial)
        return 1


if __name__ == "__main__":
    sys.exit(run_cli(sys.argv[1:]))
