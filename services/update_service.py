"""به‌روزرسانی خودکار درون‌برنامه‌ای در جدول مستقل bkiso.bk_app_releases."""
from datetime import datetime
import hashlib
import os
import sys

from sqlalchemy import Column, DateTime, Integer, LargeBinary, MetaData, String, func, inspect, select, text
from sqlalchemy.orm import declarative_base, deferred

from database.models import SCHEMA_NAME

ReleaseBase = declarative_base(metadata=MetaData(schema=SCHEMA_NAME))

CHUNK = 2 * 1024 * 1024
KEEP_RELEASES = 2


class AppRelease(ReleaseBase):
    __tablename__ = "bk_app_releases"
    id = Column(Integer, primary_key=True)
    version = Column(String(20), unique=True, nullable=False)
    notes = Column(String(2000))
    file_name = Column(String(200), nullable=False)
    size = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    data = deferred(Column(LargeBinary, nullable=False))
    published_at = Column(DateTime, default=datetime.now)
    published_by = Column(String(100))


def parse_version(text_ver) -> tuple[int, ...]:
    try:
        return tuple(int(p) for p in str(text_ver).strip().split("."))
    except ValueError:
        return (0,)


def current_version() -> str:
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))
    )
    try:
        with open(os.path.join(base, "version.txt"), encoding="utf-8-sig") as f:
            return f.read().strip()
    except OSError:
        return "0"


def latest_release(engine):
    schema_arg = None if engine.dialect.name == "sqlite" else SCHEMA_NAME
    if not inspect(engine).has_table(AppRelease.__tablename__, schema=schema_arg):
        return None
    table = AppRelease.__table__
    cols = [
        table.c.id,
        table.c.version,
        table.c.notes,
        table.c.file_name,
        table.c.size,
        table.c.sha256,
        table.c.published_at,
    ]
    with engine.connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(select(*cols))]
    return max(rows, key=lambda r: parse_version(r["version"])) if rows else None


def newer_release(engine, version=None):
    rel = latest_release(engine)
    if rel and parse_version(rel["version"]) > parse_version(version or current_version()):
        return rel
    return None


def download(engine, release, dest_path, progress=None):
    data_col = AppRelease.__table__.c.data
    digest = hashlib.sha256()
    done = 0
    tmp = dest_path + ".part"
    with engine.connect() as conn, open(tmp, "wb") as f:
        while done < release["size"]:
            n = min(CHUNK, release["size"] - done)
            chunk = conn.execute(
                select(func.substr(data_col, done + 1, n)).where(
                    AppRelease.__table__.c.id == release["id"]
                )
            ).scalar()
            if not chunk:
                break
            chunk = bytes(chunk)
            f.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, release["size"])
    if done != release["size"] or digest.hexdigest() != release["sha256"]:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise RuntimeError("فایل دانلودشده ناقص یا خراب است؛ دوباره تلاش کنید.")
    os.replace(tmp, dest_path)
    return dest_path


def publish(engine, installer_path, version, notes="", published_by=None, keep=KEEP_RELEASES):
    with open(installer_path, "rb") as f:
        data = f.read()
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA_NAME}"))
    ReleaseBase.metadata.create_all(engine)
    table = AppRelease.__table__
    with engine.begin() as conn:
        conn.execute(table.delete().where(table.c.version == version))
        conn.execute(
            table.insert().values(
                version=version,
                notes=notes or None,
                file_name=os.path.basename(installer_path),
                size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                data=data,
                published_at=datetime.now(),
                published_by=published_by,
            )
        )
        rows = conn.execute(select(table.c.id, table.c.version)).all()
        old = sorted(rows, key=lambda r: parse_version(r.version))[:-keep] if keep > 0 else []
        if old:
            conn.execute(table.delete().where(table.c.id.in_([r.id for r in old])))
    return len(data)
