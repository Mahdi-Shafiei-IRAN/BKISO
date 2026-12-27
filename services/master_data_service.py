"""مدیریت مقادیر پایه (Master Data) با کنترل محرمانگی و محافظت از سوابق تاریخی."""
from datetime import datetime
import re

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database.models import (
    BackupServiceItem,
    BackupSheet,
    ChecklistForm,
    BackupTypeItem,
    OperatorItem,
    StorageTypeItem,
)
from services.audit_service import add_audit_event
from services.access import check_session, require_admin


class ValidationError(Exception):
    pass


# الگوهای تشخیص ورود ناخواسته IP یا مسیر شبکه / درایو (رعایت اصل عدم ثبت داده محرمانه)
_IPV4_RE = re.compile(r"(?:^|\D)(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\D|$)")
_UNC_OR_DRIVE_RE = re.compile(r"(\\\\[^\s\\]+|[A-Za-z]:\\|smb://|ftp://|sftp://)", re.IGNORECASE)

ENTITY_CONFIG = {
    "SERVICE": {
        "model": BackupServiceItem,
        "fk_col": BackupSheet.service_id,
        "fa_name": "سرویس بکاپ",
        "has_code": True,
        "has_desc": True,
    },
    "OPERATOR": {
        "model": OperatorItem,
        "fk_col": BackupSheet.operator_id,
        "fa_name": "کارشناس",
        "has_code": False,
        "has_desc": False,
    },
    "BACKUP_TYPE": {
        "model": BackupTypeItem,
        "fk_col": BackupSheet.backup_type_id,
        "fa_name": "نوع بکاپ",
        "has_code": False,
        "has_desc": True,
    },
    "STORAGE_TYPE": {
        "model": StorageTypeItem,
        "fk_col": BackupSheet.storage_type_id,
        "fa_name": "نوع بستر ذخیره‌سازی",
        "has_code": False,
        "has_desc": True,
    },
}


def ensure_no_confidential_address(text: str | None, field_label: str = "متن") -> None:
    """جلوگیری از ثبت تصادفی IP سرور یا مسیر واقعی شبکه در عناوین و توضیحات."""
    if not text:
        return
    if _IPV4_RE.search(text) or _UNC_OR_DRIVE_RE.search(text):
        raise ValidationError(
            f"در فیلد «{field_label}» ثبت آدرس IP یا مسیر شبکه/پوشه مجاز نیست؛ "
            "صرفاً عنوان کلی و مجاز ممیزی را وارد کنید."
        )


def _cfg(kind: str) -> dict:
    if kind not in ENTITY_CONFIG:
        raise ValueError(f"Unknown master entity kind: {kind}")
    return ENTITY_CONFIG[kind]


def list_items(db: Session, kind: str, active_only: bool = False):
    model = _cfg(kind)["model"]
    q = db.query(model).populate_existing()
    owner = check_session(db).scope
    if kind == "OPERATOR" and owner is not None:
        q = q.filter(OperatorItem.id == owner)
    if active_only:
        q = q.filter(model.is_active.is_(True))
    return q.order_by(model.sort_order.asc(), model.id.asc()).all()


def usage_counts_map(db: Session, kind: str) -> dict[int, int]:
    require_admin(db)
    fk_col = _cfg(kind)["fk_col"]
    rows = db.query(fk_col, func.count(BackupSheet.id)).group_by(fk_col).all()
    counts = {int(k): int(cnt) for k, cnt in rows if k is not None}
    if kind == "OPERATOR":
        for owner, count in db.query(ChecklistForm.operator_id, func.count()).group_by(ChecklistForm.operator_id):
            if owner is not None:
                counts[owner] = counts.get(owner, 0) + count
    return counts


def usage_count(db: Session, kind: str, item_id: int) -> int:
    require_admin(db)
    fk_col = _cfg(kind)["fk_col"]
    count = db.query(func.count(BackupSheet.id)).filter(fk_col == item_id).scalar() or 0
    if kind == "OPERATOR":
        count += db.query(ChecklistForm).filter_by(operator_id=item_id).count()
    return count


def save_item(
    db: Session,
    kind: str,
    title: str,
    auth_account: str = "admin",
    item_id: int | None = None,
    code: str | None = None,
    description: str | None = None,
    is_active: bool = True,
):
    auth_account = require_admin(db).username
    cfg = _cfg(kind)
    model = cfg["model"]
    fa_name = cfg["fa_name"]

    title = (title or "").strip()
    code = (code or "").strip() or None
    description = (description or "").strip() or None

    if not title:
        raise ValidationError(f"عنوان {fa_name} الزامی است.")
    ensure_no_confidential_address(title, f"عنوان {fa_name}")
    if code:
        ensure_no_confidential_address(code, f"کد {fa_name}")
    if description:
        ensure_no_confidential_address(description, f"توضیحات {fa_name}")

    dup_q = db.query(model).filter(func.lower(model.title) == title.lower())
    if item_id is not None:
        dup_q = dup_q.filter(model.id != item_id)
    if dup_q.first():
        raise ValidationError(f"{fa_name} با عنوان «{title}» از قبل تعریف شده است.")

    if cfg["has_code"] and code:
        code_q = db.query(model).filter(func.lower(model.service_code) == code.lower())
        if item_id is not None:
            code_q = code_q.filter(model.id != item_id)
        if code_q.first():
            raise ValidationError(f"کد سرویس «{code}» تکراری است.")

    try:
        if item_id is None:
            max_order = db.query(func.max(model.sort_order)).scalar() or 0
            obj = model(
                title=title,
                sort_order=int(max_order) + 1,
                is_active=bool(is_active),
            )
            if cfg["has_code"]:
                obj.service_code = code
            if cfg["has_desc"]:
                obj.description = description
            db.add(obj)
            db.flush()
            add_audit_event(
                db,
                auth_account=auth_account,
                action="CREATE",
                entity_type=kind,
                entity_id=obj.id,
                summary=f"افزودن {fa_name} جدید: «{title}»",
                details={"title": title, "code": code, "is_active": bool(is_active)},
            )
        else:
            obj = db.get(model, item_id)
            if not obj:
                raise ValidationError(f"{fa_name} مورد نظر یافت نشد.")
            before = {
                "title": obj.title,
                "code": getattr(obj, "service_code", None),
                "description": getattr(obj, "description", None),
                "is_active": obj.is_active,
            }
            obj.title = title
            obj.is_active = bool(is_active)
            obj.updated_at = datetime.now()
            if cfg["has_code"]:
                obj.service_code = code
            if cfg["has_desc"]:
                obj.description = description
            add_audit_event(
                db,
                auth_account=auth_account,
                action="UPDATE",
                entity_type=kind,
                entity_id=obj.id,
                summary=f"ویرایش {fa_name}: «{before['title']}» ← «{title}»",
                details={"before": before, "after": {"title": title, "code": code, "is_active": bool(is_active)}},
            )
        db.commit()
        return obj
    except IntegrityError as exc:
        db.rollback()
        raise ValidationError(f"امکان ثبت تکراری برای {fa_name} وجود ندارد.") from exc
    except Exception:
        db.rollback()
        raise


def set_item_active(db: Session, kind: str, item_id: int, is_active: bool, auth_account: str = "admin", *, commit=True):
    auth_account = require_admin(db).username
    cfg = _cfg(kind)
    model = cfg["model"]
    fa_name = cfg["fa_name"]
    obj = db.get(model, item_id)
    if not obj:
        raise ValidationError(f"{fa_name} مورد نظر یافت نشد.")
    if bool(obj.is_active) == bool(is_active):
        return obj
    obj.is_active = bool(is_active)
    obj.updated_at = datetime.now()
    action = "ACTIVATE" if is_active else "DEACTIVATE"
    state_fa = "فعال" if is_active else "غیرفعال"
    add_audit_event(
        db,
        auth_account=auth_account,
        action=action,
        entity_type=kind,
        entity_id=obj.id,
        summary=f"تغییر وضعیت {fa_name} «{obj.title}» به {state_fa}",
    )
    if commit:
        db.commit()
    return obj


def delete_item(db: Session, kind: str, item_id: int, auth_account: str = "admin", *, commit=True) -> None:
    """حذف فیزیکی فقط در صورت نداشتن وابستگی در گزارش‌های تاریخی."""
    auth_account = require_admin(db).username
    cfg = _cfg(kind)
    model = cfg["model"]
    fa_name = cfg["fa_name"]
    obj = db.get(model, item_id)
    if not obj:
        raise ValidationError(f"{fa_name} مورد نظر یافت نشد.")

    used = usage_count(db, kind, item_id)
    if used > 0:
        raise ValidationError(
            f"این {fa_name} در {used} برگه گزارش ثبت‌شده استفاده شده است و برای حفظ یکپارچگی "
            "گزارش‌های تاریخی قابل حذف نیست. به جای حذف، آن را «غیرفعال» کنید."
        )

    title = obj.title
    try:
        db.delete(obj)
        add_audit_event(
            db,
            auth_account=auth_account,
            action="DELETE",
            entity_type=kind,
            entity_id=item_id,
            summary=f"حذف کامل {fa_name} بدون سابقه: «{title}»",
        )
        if commit:
            db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ValidationError(
            f"این {fa_name} دارای وابستگی در گزارش‌هاست و فقط قابل غیرفعال‌سازی است."
        ) from exc


def apply_batch(db, kind, changes, auth_account):
    """None deletes an unused entry. A boolean sets the active state."""
    try:
        for item_id, state in changes.items():
            if state is None:
                delete_item(db, kind, item_id, auth_account, commit=False)
            else:
                set_item_active(db, kind, item_id, state, auth_account, commit=False)
        db.commit()
    except Exception:
        db.rollback()
        raise


def move_item(db: Session, kind: str, item_id: int, delta: int) -> None:
    """جابه‌جایی ترتیب نمایش آیتم در لیست‌ها (▲ / ▼)."""
    require_admin(db)
    items = list_items(db, kind, active_only=False)
    for idx, it in enumerate(items, start=1):
        it.sort_order = idx
    pos = next((i for i, it in enumerate(items) if it.id == item_id), None)
    if pos is None:
        return
    new_pos = pos + delta
    if new_pos < 0 or new_pos >= len(items):
        db.commit()
        return
    items[pos].sort_order, items[new_pos].sort_order = items[new_pos].sort_order, items[pos].sort_order
    db.commit()
