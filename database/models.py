"""مدل‌های دیتابیس سامانه مدیریت گزارش‌های پشتیبان‌گیری (ISO 27001).

اصول کلیدی این طراحی:
  1. تمام جداول در اسکیمای مستقل `bkiso` و با پیشوند `bk_` تعریف شده‌اند تا هیچ‌گونه
     تداخلی با جداول اسکیمای `public` برنامه مرجع (ITServiceLog) نداشته باشند.
  2. هیچ فیلدی برای نام و نام خانوادگی کارشناسان، مسیر واقعی شبکه (IP / UNC) یا
     نام‌های محرمانه داخلی در کل اسکیمای دیتابیس وجود ندارد (Zero-Secret Design).
  3. برگه‌های گزارش ماهانه علاوه بر کلید خارجی RESTRICT، دارای فیلدهای Snapshot هستند
     تا با ویرایش یا غیرفعال‌سازی مقادیر پایه در آینده، گزارش‌های تاریخی قبلی تغییر نکنند.
"""
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base, relationship

SCHEMA_NAME = "bkiso"
metadata_obj = MetaData(schema=SCHEMA_NAME)
Base = declarative_base(metadata=metadata_obj)


class AuthAccount(Base):
    """حساب مدیر ورود به سامانه با سطح دسترسی مدیر و هش امن bcrypt."""

    __tablename__ = "bk_auth_accounts"

    id = Column(Integer, primary_key=True)
    username = Column(String(50), unique=True, nullable=False)
    password_hash = Column(String(128), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    failed_attempts = Column(Integer, nullable=False, default=0)
    locked_until = Column(DateTime, nullable=True)
    password_changed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class BackupServiceItem(Base):
    """فهرست سرویس‌های پشتیبان‌گیری (صرفاً عنوان و کد مجاز ممیزی، بدون IP و نام محرمانه)."""

    __tablename__ = "bk_services"
    __table_args__ = (
        Index("ix_bk_services_active_order", "is_active", "sort_order"),
    )

    id = Column(Integer, primary_key=True)
    service_code = Column(String(50), unique=True, nullable=True)
    title = Column(String(150), unique=True, nullable=False)
    description = Column(String(400), nullable=True)
    sort_order = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    def display_label(self) -> str:
        if self.service_code:
            return f"{self.service_code} — {self.title}"
        return self.title


class OperatorItem(Base):
    """عناوین کدگذاری‌شده کارشناسان (مانند کارشناس ۱، کارشناس ۲؛ بدون نام شخصی)."""

    __tablename__ = "bk_operators"
    __table_args__ = (
        Index("ix_bk_operators_active_order", "is_active", "sort_order"),
    )

    id = Column(Integer, primary_key=True)
    title = Column(String(80), unique=True, nullable=False)
    sort_order = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class OperatorLogin(Base):
    """Keep operator credentials out of the admin table read by legacy clients."""
    __tablename__ = "bk_operator_logins"
    operator_id = Column(Integer, ForeignKey(f"{SCHEMA_NAME}.bk_operators.id", ondelete="CASCADE"),
                         primary_key=True)
    username = Column(String(50), unique=True, nullable=False)
    password_hash = Column(String(128), nullable=False)
    failed_attempts = Column(Integer, nullable=False, default=0)
    locked_until = Column(DateTime)
    password_changed_at = Column(DateTime, nullable=False, default=datetime.now)


class ManagerGrant(Base):
    __tablename__ = "bk_manager_grants"
    operator_id = Column(Integer, ForeignKey(f"{SCHEMA_NAME}.bk_operator_logins.operator_id",
                         ondelete="CASCADE"), primary_key=True)


class ReviewState(Base):
    __tablename__ = "bk_supervisor_reviews"
    key = Column(String(80), primary_key=True)
    version = Column(String(80), nullable=False)
    approvals = Column(Text, nullable=False)


class ChecklistGrant(Base):
    __tablename__ = "bk_checklist_grants"
    operator_id = Column(Integer, ForeignKey(f"{SCHEMA_NAME}.bk_operators.id", ondelete="CASCADE"),
                         primary_key=True)


class ChecklistForm(Base):
    __tablename__ = "bk_checklist_forms"
    # One form per owner and period. Month zero denotes the annual assessment.
    key = Column(String(64), primary_key=True)
    operator_id = Column(Integer, ForeignKey(f"{SCHEMA_NAME}.bk_operators.id", ondelete="RESTRICT"),
                         index=True)
    payload = Column(Text, nullable=False)
    revision = Column(Integer, nullable=False)
    __mapper_args__ = {"version_id_col": revision}


class BackupTypeItem(Base):
    """انواع بکاپ قابل توسعه توسط مدیر (مانند Full، Incremental، Differential)."""

    __tablename__ = "bk_backup_types"
    __table_args__ = (
        Index("ix_bk_backup_types_active_order", "is_active", "sort_order"),
    )

    id = Column(Integer, primary_key=True)
    title = Column(String(100), unique=True, nullable=False)
    description = Column(String(300), nullable=True)
    sort_order = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class StorageTypeItem(Base):
    """نوع کلی بستر ذخیره‌سازی بدون مسیر یا IP (مانند سرور بکاپ، NAS، هارد اکسترنال، Tape)."""

    __tablename__ = "bk_storage_types"
    __table_args__ = (
        Index("ix_bk_storage_types_active_order", "is_active", "sort_order"),
    )

    id = Column(Integer, primary_key=True)
    title = Column(String(100), unique=True, nullable=False)
    description = Column(String(300), nullable=True)
    sort_order = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class BackupSheet(Base):
    """برگه گزارش بکاپ یک سرویس در یک ماه و سال شمسی مشخص."""

    __tablename__ = "bk_backup_sheets"
    __table_args__ = (
        UniqueConstraint(
            "service_id",
            "operator_id",
            "backup_type_id",
            "storage_type_id",
            "jalali_year",
            "jalali_month",
            name="uq_bk_sheet_owner_ym",
        ),
        CheckConstraint("jalali_year >= 1380 AND jalali_year <= 1460", name="ck_bk_sheet_year"),
        CheckConstraint("jalali_month >= 1 AND jalali_month <= 12", name="ck_bk_sheet_month"),
        Index("ix_bk_sheets_ym", "jalali_year", "jalali_month"),
        Index("ix_bk_sheets_service_ym", "service_id", "jalali_year", "jalali_month"),
        Index("ix_bk_sheets_operator", "operator_id"),
    )

    id = Column(Integer, primary_key=True)

    service_id = Column(
        Integer,
        ForeignKey(f"{SCHEMA_NAME}.bk_services.id", ondelete="RESTRICT"),
        nullable=False,
    )
    operator_id = Column(
        Integer,
        ForeignKey(f"{SCHEMA_NAME}.bk_operators.id", ondelete="RESTRICT"),
        nullable=False,
    )
    backup_type_id = Column(
        Integer,
        ForeignKey(f"{SCHEMA_NAME}.bk_backup_types.id", ondelete="RESTRICT"),
        nullable=False,
    )
    storage_type_id = Column(
        Integer,
        ForeignKey(f"{SCHEMA_NAME}.bk_storage_types.id", ondelete="RESTRICT"),
        nullable=False,
    )

    jalali_year = Column(Integer, nullable=False)
    jalali_month = Column(Integer, nullable=False)

    # Snapshotهای تاریخی برای مصون ماندن گزارش‌های قدیمی از تغییرات آتی مقادیر پایه
    service_code_snapshot = Column(String(50), nullable=True)
    service_title_snapshot = Column(String(150), nullable=False)
    operator_title_snapshot = Column(String(80), nullable=False)
    backup_type_snapshot = Column(String(100), nullable=False)
    storage_type_snapshot = Column(String(100), nullable=False)

    notes = Column(String(500), nullable=True)
    created_by_account = Column(String(50), nullable=False, default="admin")
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    service = relationship("BackupServiceItem")
    operator = relationship("OperatorItem")
    backup_type = relationship("BackupTypeItem")
    storage_type = relationship("StorageTypeItem")
    days = relationship(
        "BackupSheetDay",
        back_populates="sheet",
        cascade="all, delete-orphan",
        order_by="BackupSheetDay.jalali_day",
    )

    def checked_day_numbers(self) -> list[int]:
        return sorted(d.jalali_day for d in self.days)


class BackupSheetDay(Base):
    """هر روز تیک‌خورده از ماه شمسی در یک برگه گزارش بکاپ."""

    __tablename__ = "bk_backup_sheet_days"
    __table_args__ = (
        UniqueConstraint("sheet_id", "jalali_day", name="uq_bk_sheet_day"),
        CheckConstraint("jalali_day >= 1 AND jalali_day <= 31", name="ck_bk_day_range"),
        Index("ix_bk_sheet_days_gdate", "gregorian_date"),
    )

    id = Column(Integer, primary_key=True)
    sheet_id = Column(
        Integer,
        ForeignKey(f"{SCHEMA_NAME}.bk_backup_sheets.id", ondelete="CASCADE"),
        nullable=False,
    )
    jalali_day = Column(Integer, nullable=False)
    jalali_date = Column(String(10), nullable=False)
    gregorian_date = Column(Date, nullable=False)

    sheet = relationship("BackupSheet", back_populates="days")


class AuditEvent(Base):
    """تاریخچه عملیات سیستمی با نگهداری هفت‌روزه."""

    __tablename__ = "bk_audit_events"
    __table_args__ = (
        Index("ix_bk_audit_occurred", "occurred_at"),
        Index("ix_bk_audit_entity", "entity_type", "entity_id"),
    )

    id = Column(Integer, primary_key=True)
    occurred_at = Column(DateTime, nullable=False, default=datetime.now)
    jalali_datetime = Column(String(25), nullable=False)
    auth_account = Column(String(50), nullable=False)
    action = Column(String(30), nullable=False)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(Integer, nullable=True)
    summary = Column(String(500), nullable=False)
    details_json = Column(Text, nullable=True)
