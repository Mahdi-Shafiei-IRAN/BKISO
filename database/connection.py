"""اتصال به دیتابیس، ساخت اسکیمای ایزوله bkiso و مقداردهی اولیه امن."""
import bcrypt
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from database import config
from database.models import (
    AuthAccount,
    BackupTypeItem,
    Base,
    OperatorItem,
    SCHEMA_NAME,
    StorageTypeItem,
)
from utils.logger import log

DB_URL = config.database_url()

_engine_kwargs = {"echo": False, "future": True}
if DB_URL.startswith("sqlite"):
    # ترجمه اسکیمای bkiso به پیش‌فرض SQLite برای اجرای یکسان مدل‌ها در محیط محلی و pytest
    _engine_kwargs["execution_options"] = {"schema_translate_map": {SCHEMA_NAME: None}}
else:
    _engine_kwargs.update(
        pool_pre_ping=True,
        pool_recycle=900,
        pool_size=5,
        max_overflow=10,
    )
    if DB_URL.startswith("postgresql"):
        _engine_kwargs["connect_args"] = {
            "connect_timeout": 5,
            "keepalives": 1,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 3,
            "options": "-c statement_timeout=30000",
        }

engine = create_engine(DB_URL, **_engine_kwargs)

if DB_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    bind=engine,
)


def end_read_transaction(db):
    """بستن تراکنش فقط‌خواندنی برای جلوگیری از ماندن اتصال در حالت idle in transaction."""
    if db is None:
        return
    if not db.new and not db.dirty and not db.deleted and db.in_transaction():
        try:
            db.commit()
        except Exception:
            db.rollback()


def _ensure_schema(target_engine=None):
    """ایجاد اسکیمای مستقل bkiso در PostgreSQL / SQL Server بدون دست زدن به public."""
    eng = target_engine or engine
    if eng.dialect.name == "postgresql":
        with eng.begin() as conn:
            conn.execute(text("SET LOCAL lock_timeout = '5s'"))
            conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA_NAME}"))
    elif eng.dialect.name == "mssql":
        with eng.begin() as conn:
            conn.execute(
                text(
                    f"IF NOT EXISTS (SELECT * FROM sys.schemas WHERE name = '{SCHEMA_NAME}') "
                    f"EXEC('CREATE SCHEMA [{SCHEMA_NAME}]')"
                )
            )


def _seed_defaults(db):
    """مقداردهی اولیه حساب مشترک Admin و مقادیر پایه استاندارد در نصب تازه."""
    changed = False

    if not db.query(AuthAccount).first():
        hashed = bcrypt.hashpw(b"admin", bcrypt.gensalt()).decode("utf-8")
        db.add(
            AuthAccount(
                username="admin",
                password_hash=hashed,
                is_active=True,
                failed_attempts=0,
            )
        )
        changed = True

    if not db.query(OperatorItem).first():
        for idx, title in enumerate(("کارشناس ۱", "کارشناس ۲", "کارشناس ۳"), start=1):
            db.add(OperatorItem(title=title, sort_order=idx, is_active=True))
        changed = True

    if not db.query(BackupTypeItem).first():
        defaults = [
            ("Full", "پشتیبان‌گیری کامل"),
            ("Incremental", "پشتیبان‌گیری افزایشی"),
            ("Differential", "پشتیبان‌گیری تفاضلی"),
        ]
        for idx, (title, desc) in enumerate(defaults, start=1):
            db.add(
                BackupTypeItem(
                    title=title,
                    description=desc,
                    sort_order=idx,
                    is_active=True,
                )
            )
        changed = True

    if not db.query(StorageTypeItem).first():
        storage_defaults = [
            ("سرور بکاپ", "ذخیره‌سازی روی سرور پشتیبان"),
            ("NAS", "ذخیره‌ساز تحت شبکه"),
            ("هارد اکسترنال", "رسانه جانبی آفلاین"),
            ("Tape", "نوار پشتیبان"),
        ]
        for idx, (title, desc) in enumerate(storage_defaults, start=1):
            db.add(
                StorageTypeItem(
                    title=title,
                    description=desc,
                    sort_order=idx,
                    is_active=True,
                )
            )
        changed = True

    if changed:
        db.commit()


def init_db():
    """راه‌اندازی امن اسکیما، جداول و داده‌های پایه اولیه."""
    try:
        _ensure_schema(engine)
        Base.metadata.create_all(bind=engine)
        with SessionLocal() as db:
            _seed_defaults(db)
            end_read_transaction(db)
    except Exception as exc:
        log.error("Database initialization failed: %s", exc)
        raise
