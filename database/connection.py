"""اتصال به دیتابیس، ساخت اسکیمای ایزوله bkiso و مقداردهی اولیه امن."""
import bcrypt
from sqlalchemy import create_engine, event, inspect, text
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
    """مقداردهی اولیه حساب مدیر و مقادیر پایه استاندارد در نصب تازه."""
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


def migrate_sheet_ownership(eng):
    """Upgrade the legacy key in one transaction without changing existing owners."""
    old = "uq_bk_sheet_service_type_storage_ym"
    schema = None if eng.dialect.name == "sqlite" else SCHEMA_NAME

    def needs_upgrade(conn):
        return any(c["name"] == old for c in inspect(conn).get_unique_constraints(
            "bk_backup_sheets", schema=schema))

    if not needs_upgrade(eng):
        return
    with eng.begin() as conn:
        if eng.dialect.name == "postgresql":
            conn.exec_driver_sql("SET LOCAL lock_timeout = '10s'")
            conn.exec_driver_sql("LOCK TABLE bkiso.bk_backup_sheets IN ACCESS EXCLUSIVE MODE")
        elif eng.dialect.name == "sqlite":
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        if not needs_upgrade(conn):
            return
        if eng.dialect.name == "sqlite":
            # Keep child rows while replacing SQLite's inline UNIQUE constraint.
            from database.models import BackupSheet
            from sqlalchemy.schema import CreateTable, CreateIndex
            table = BackupSheet.__table__
            ddl = str(CreateTable(table).compile(dialect=eng.dialect)).replace("bkiso.", "")
            conn.exec_driver_sql(ddl.replace("CREATE TABLE bk_backup_sheets ",
                                             "CREATE TABLE bk_sheets_new ", 1))
            names = ", ".join(c.name for c in table.columns)
            conn.exec_driver_sql(f"INSERT INTO bk_sheets_new ({names}) SELECT {names} FROM bk_backup_sheets")
            conn.exec_driver_sql("CREATE TEMP TABLE saved_days AS SELECT * FROM bk_backup_sheet_days")
            conn.exec_driver_sql("DROP TABLE bk_backup_sheets")
            conn.exec_driver_sql("ALTER TABLE bk_sheets_new RENAME TO bk_backup_sheets")
            conn.exec_driver_sql("INSERT OR IGNORE INTO bk_backup_sheet_days SELECT * FROM saved_days")
            conn.exec_driver_sql("DROP TABLE saved_days")
            for idx in table.indexes:
                conn.exec_driver_sql(str(CreateIndex(idx).compile(dialect=eng.dialect)).replace("bkiso.", ""))
        else:
            conn.exec_driver_sql("ALTER TABLE bkiso.bk_backup_sheets ADD CONSTRAINT uq_bk_sheet_owner_ym "
                                 "UNIQUE (service_id, operator_id, backup_type_id, storage_type_id, "
                                 "jalali_year, jalali_month)")
            conn.exec_driver_sql(f"ALTER TABLE bkiso.bk_backup_sheets DROP CONSTRAINT {old}")


def init_db():
    """راه‌اندازی امن اسکیما، جداول و داده‌های پایه اولیه."""
    try:
        _ensure_schema(engine)
        Base.metadata.create_all(bind=engine)
        migrate_sheet_ownership(engine)
        with SessionLocal() as db:
            _seed_defaults(db)
            end_read_transaction(db)
    except Exception as exc:
        log.error("Database initialization failed: %s", exc)
        raise
