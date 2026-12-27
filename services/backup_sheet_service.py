"""منطق ثبت، بارگذاری، ویرایش، فیلتر و صفحه‌بندی برگه‌های گزارش بکاپ ماهانه/سالیانه."""
from datetime import datetime
import math

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from database.models import (
    BackupServiceItem,
    BackupSheet,
    BackupSheetDay,
    BackupTypeItem,
    OperatorItem,
    StorageTypeItem,
)
from services.audit_service import add_audit_event
from services.access import check_session
from services.master_data_service import ValidationError, ensure_no_confidential_address
from utils import jalali


def _sheets(db, *, lock=False):
    actor = check_session(db, lock=lock)
    query = db.query(BackupSheet)
    if actor.scope is not None:
        query = query.filter(BackupSheet.operator_id == actor.scope)
    return query.with_for_update() if lock else query


def find_sheet(
    db: Session,
    service_id: int,
    backup_type_id: int,
    storage_type_id: int,
    jalali_year: int,
    jalali_month: int,
    operator_id: int,
    *, lock=False,
) -> BackupSheet | None:
    """جست‌وجوی برگه ماهانه موجود برای بارگذاری خودکار تیک‌های قبلی."""
    if not all((service_id, operator_id, backup_type_id, storage_type_id, jalali_year, jalali_month)):
        return None
    return (
        _sheets(db, lock=lock)
        .populate_existing()
        .options(selectinload(BackupSheet.days))
        .filter(
            BackupSheet.service_id == int(service_id),
            BackupSheet.operator_id == int(operator_id),
            BackupSheet.backup_type_id == int(backup_type_id),
            BackupSheet.storage_type_id == int(storage_type_id),
            BackupSheet.jalali_year == int(jalali_year),
            BackupSheet.jalali_month == int(jalali_month),
        )
        .first()
    )


def get_sheet_by_id(db: Session, sheet_id: int) -> BackupSheet | None:
    return (
        _sheets(db)
        .populate_existing()
        .options(selectinload(BackupSheet.days))
        .filter(BackupSheet.id == int(sheet_id))
        .first()
    )


def other_backups_in_month(
    db: Session,
    service_id: int,
    jalali_year: int,
    jalali_month: int,
    exclude_sheet_id: int | None = None,
) -> dict[int, list[str]]:
    """سایر انواع بکاپ ثبت‌شده برای همین سرویس در همین ماه (برای راهنمای بصری روی تقویم)."""
    if not service_id:
        return {}
    q = (
        _sheets(db)
        .options(selectinload(BackupSheet.days))
        .filter(
            BackupSheet.service_id == int(service_id),
            BackupSheet.jalali_year == int(jalali_year),
            BackupSheet.jalali_month == int(jalali_month),
        )
    )
    if exclude_sheet_id is not None:
        q = q.filter(BackupSheet.id != int(exclude_sheet_id))

    out: dict[int, list[str]] = {}
    for sh in q.all():
        tag = f"{sh.backup_type_snapshot} ({sh.storage_type_snapshot})"
        for d in sh.days:
            out.setdefault(d.jalali_day, []).append(tag)
    return out


def validate_sheet_payload(
    service_id: int | None,
    operator_id: int | None,
    backup_type_id: int | None,
    storage_type_id: int | None,
    jalali_year: int | None,
    jalali_month: int | None,
    checked_days: list[int] | set[int],
    notes: str | None = None,
) -> list[int]:
    if not service_id:
        raise ValidationError("لطفاً «نام سرویس بکاپ» را انتخاب کنید.")
    if not operator_id:
        raise ValidationError("لطفاً «کارشناس» انجام‌دهنده را انتخاب کنید.")
    if not backup_type_id:
        raise ValidationError("لطفاً «نوع بکاپ» را انتخاب کنید.")
    if not storage_type_id:
        raise ValidationError("لطفاً «نوع بستر ذخیره‌سازی» را انتخاب کنید.")
    if not jalali_year or not (1380 <= int(jalali_year) <= 1460):
        raise ValidationError("سال شمسی انتخاب‌شده معتبر نیست.")
    if not jalali_month or not (1 <= int(jalali_month) <= 12):
        raise ValidationError("ماه شمسی انتخاب‌شده معتبر نیست.")

    max_day = jalali.days_in_month(int(jalali_year), int(jalali_month))
    clean_days = sorted({int(d) for d in (checked_days or ())})
    if not clean_days:
        raise ValidationError(
            f"حداقل یک روز از ماه «{jalali.month_label(jalali_year, jalali_month)}» را تیک بزنید."
        )
    for d in clean_days:
        if not (1 <= d <= max_day):
            raise ValidationError(
                f"روز {d} برای ماه {jalali.month_name(jalali_month)} {jalali_year} "
                f"(دارای {max_day} روز) معتبر نیست."
            )

    if notes:
        ensure_no_confidential_address(notes, "توضیحات")

    return clean_days


def save_monthly_sheet(
    db: Session,
    service_id: int,
    operator_id: int,
    backup_type_id: int,
    storage_type_id: int,
    jalali_year: int,
    jalali_month: int,
    checked_days: list[int] | set[int],
    auth_account: str = "admin",
    notes: str | None = None,
) -> tuple[BackupSheet, bool]:
    """ثبت یا به‌روزرسانی اتمیک یک برگه ماهانه و روزهای تیک‌خورده آن.

    خروجی: (sheet, created_new) — در صورت وجود برگه قبلی برای همان ترکیب
    (کارشناس + سرویس + نوع بکاپ + نوع بستر + سال + ماه)، همان برگه به‌روزرسانی می‌شود.
    """
    clean_days = validate_sheet_payload(
        service_id=service_id,
        operator_id=operator_id,
        backup_type_id=backup_type_id,
        storage_type_id=storage_type_id,
        jalali_year=jalali_year,
        jalali_month=jalali_month,
        checked_days=checked_days,
        notes=notes,
    )
    jy, jm = int(jalali_year), int(jalali_month)
    notes_clean = (notes or "").strip() or None

    actor = check_session(db)
    auth_account = actor.username
    if actor.scope is not None and actor.scope != int(operator_id):
        raise ValidationError("فقط ثبت یا ویرایش گزارش خودتان مجاز است.")
    service = db.get(BackupServiceItem, int(service_id))
    operator = db.get(OperatorItem, int(operator_id))
    btype = db.get(BackupTypeItem, int(backup_type_id))
    stype = db.get(StorageTypeItem, int(storage_type_id))

    if not service:
        raise ValidationError("سرویس بکاپ انتخاب‌شده در دیتابیس یافت نشد.")
    if not operator:
        raise ValidationError("کارشناس انتخاب‌شده در دیتابیس یافت نشد.")
    if not btype:
        raise ValidationError("نوع بکاپ انتخاب‌شده در دیتابیس یافت نشد.")
    if not stype:
        raise ValidationError("نوع بستر ذخیره‌سازی انتخاب‌شده در دیتابیس یافت نشد.")

    try:
        sheet = find_sheet(db, service.id, btype.id, stype.id, jy, jm, operator.id, lock=True)
        created_new = sheet is None
        now = datetime.now()

        if created_new:
            for item, label in (
                (service, "سرویس بکاپ"),
                (operator, "کارشناس"),
                (btype, "نوع بکاپ"),
                (stype, "نوع بستر ذخیره‌سازی"),
            ):
                if not item.is_active:
                    raise ValidationError(f"{label} انتخاب‌شده غیرفعال است.")

            sheet = BackupSheet(
                service_id=service.id,
                operator_id=operator.id,
                backup_type_id=btype.id,
                storage_type_id=stype.id,
                jalali_year=jy,
                jalali_month=jm,
                service_code_snapshot=service.service_code,
                service_title_snapshot=service.title,
                operator_title_snapshot=operator.title,
                backup_type_snapshot=btype.title,
                storage_type_snapshot=stype.title,
                notes=notes_clean,
                created_by_account=(auth_account or "admin").strip() or "admin",
                created_at=now,
                updated_at=now,
            )
            db.add(sheet)
            db.flush()
            prev_days = []
        else:
            prev_days = sheet.checked_day_numbers()
            sheet.notes = notes_clean
            sheet.updated_at = now

        # همگام‌سازی تفاضلی روزها (حذف روزهای برداشته‌شده + افزودن روزهای جدید)
        existing_by_day = {d.jalali_day: d for d in list(sheet.days)}
        target_set = set(clean_days)

        for day_num, day_obj in list(existing_by_day.items()):
            if day_num not in target_set:
                db.delete(day_obj)
        db.flush()

        for day_num in clean_days:
            if day_num not in existing_by_day:
                g_date = jalali.to_gregorian(jy, jm, day_num)
                j_str = jalali.fmt_ymd(jy, jm, day_num, sep="/")
                db.add(
                    BackupSheetDay(
                        sheet_id=sheet.id,
                        jalali_day=day_num,
                        jalali_date=j_str,
                        gregorian_date=g_date,
                    )
                )

        db.flush()

        ym_fa = jalali.month_label(jy, jm, persian_digits=False)
        if created_new:
            add_audit_event(
                db,
                auth_account=auth_account,
                action="CREATE",
                entity_type="BACKUP_SHEET",
                entity_id=sheet.id,
                summary=(
                    f"ثبت برگه بکاپ «{sheet.service_title_snapshot}» ({sheet.backup_type_snapshot}) "
                    f"برای {ym_fa} — {len(clean_days)} روز"
                ),
                details={
                    "service": sheet.service_title_snapshot,
                    "operator": sheet.operator_title_snapshot,
                    "backup_type": sheet.backup_type_snapshot,
                    "storage_type": sheet.storage_type_snapshot,
                    "year": jy,
                    "month": jm,
                    "days": clean_days,
                },
            )
        else:
            add_audit_event(
                db,
                auth_account=auth_account,
                action="UPDATE",
                entity_type="BACKUP_SHEET",
                entity_id=sheet.id,
                summary=(
                    f"ویرایش برگه بکاپ «{sheet.service_title_snapshot}» ({sheet.backup_type_snapshot}) "
                    f"برای {ym_fa} — {len(clean_days)} روز"
                ),
                details={
                    "previous_days": prev_days,
                    "new_days": clean_days,
                    "operator": sheet.operator_title_snapshot,
                },
            )

        db.commit()
        db.refresh(sheet)
        return sheet, created_new
    except IntegrityError as exc:
        db.rollback()
        raise ValidationError(
            "هم‌زمان برگه دیگری برای همین سرویس و ماه ثبت شد؛ لطفاً صفحه را بروزرسانی و مجدداً ذخیره کنید."
        ) from exc
    except Exception:
        db.rollback()
        raise


def delete_monthly_sheet(db: Session, sheet_id: int, auth_account: str = "admin") -> None:
    delete_monthly_sheets(db, [sheet_id], auth_account)


def delete_monthly_sheets(db: Session, sheet_ids, auth_account: str = "admin"):
    try:
        ids = sorted(set(sheet_ids))
        if not ids:
            return
        actor = check_session(db)
        sheets = (_sheets(db, lock=True).filter(BackupSheet.id.in_(ids))
                  .order_by(BackupSheet.id).populate_existing().options(selectinload(BackupSheet.days)).all())
        if len(sheets) != len(ids):
            raise ValidationError("برگه‌ای در دسترس نیست. هیچ برگه‌ای حذف نشد.")
        for sheet in sheets:
            _stage_sheet_delete(db, sheet, actor.username)
        db.commit()
    except Exception:
        db.rollback()
        raise


def _stage_sheet_delete(db, sheet, auth_account):
    sheet_id = sheet.id
    ym_fa = jalali.month_label(sheet.jalali_year, sheet.jalali_month, persian_digits=False)
    summary = (
        f"حذف برگه بکاپ «{sheet.service_title_snapshot}» ({sheet.backup_type_snapshot}) "
        f"مربوط به {ym_fa}"
    )
    details = {
        "service": sheet.service_title_snapshot,
        "operator": sheet.operator_title_snapshot,
        "backup_type": sheet.backup_type_snapshot,
        "storage_type": sheet.storage_type_snapshot,
        "year": sheet.jalali_year,
        "month": sheet.jalali_month,
        "days": sheet.checked_day_numbers(),
    }
    from database.models import ReviewState
    db.query(ReviewState).filter_by(key=f"B:{sheet.id}").delete(synchronize_session=False)
    db.delete(sheet)
    add_audit_event(
        db,
        auth_account=auth_account,
        action="DELETE",
        entity_type="BACKUP_SHEET",
        entity_id=sheet_id,
        summary=summary,
        details=details,
    )


def available_years(db: Session) -> list[int]:
    """فهرست سال‌های موجود در دیتابیس به همراه بازه سال‌های استاندارد اطراف سال جاری."""
    cur = jalali.current_jalali_year()
    years = set(range(cur - 5, cur + 3))
    for (y,) in _sheets(db).with_entities(BackupSheet.jalali_year).distinct().all():
        if y:
            years.add(int(y))
    return sorted(years, reverse=True)


def query_sheets(
    db: Session,
    jalali_year: int | None = None,
    month_from: int | None = None,
    month_to: int | None = None,
    service_id: int | None = None,
    operator_id: int | None = None,
    backup_type_id: int | None = None,
    storage_type_id: int | None = None,
    search: str = "",
    sort_by: str = "ym_desc",
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """جست‌وجو، فیلتر ترکیبی، مرتب‌سازی و صفحه‌بندی برگه‌های گزارش بکاپ."""
    q = _sheets(db).populate_existing().options(selectinload(BackupSheet.days))

    if jalali_year is not None:
        q = q.filter(BackupSheet.jalali_year == int(jalali_year))
    if month_from is not None and month_to is not None:
        lo, hi = min(int(month_from), int(month_to)), max(int(month_from), int(month_to))
        q = q.filter(BackupSheet.jalali_month >= lo, BackupSheet.jalali_month <= hi)
    elif month_from is not None:
        q = q.filter(BackupSheet.jalali_month >= int(month_from))
    elif month_to is not None:
        q = q.filter(BackupSheet.jalali_month <= int(month_to))

    if service_id is not None:
        q = q.filter(BackupSheet.service_id == int(service_id))
    if operator_id is not None:
        q = q.filter(BackupSheet.operator_id == int(operator_id))
    if backup_type_id is not None:
        q = q.filter(BackupSheet.backup_type_id == int(backup_type_id))
    if storage_type_id is not None:
        q = q.filter(BackupSheet.storage_type_id == int(storage_type_id))

    all_rows = q.all()

    words = [jalali.to_ascii_digits(w.strip().lower()) for w in (search or "").split() if w.strip()]
    if words:
        filtered = []
        for sh in all_rows:
            hay = " ".join(
                [
                    sh.service_code_snapshot or "",
                    sh.service_title_snapshot or "",
                    sh.operator_title_snapshot or "",
                    sh.backup_type_snapshot or "",
                    sh.storage_type_snapshot or "",
                    sh.notes or "",
                    str(sh.jalali_year),
                    jalali.month_name(sh.jalali_month),
                    ",".join(str(d) for d in sh.checked_day_numbers()),
                ]
            ).lower()
            hay = jalali.to_ascii_digits(hay)
            if all(w in hay for w in words):
                filtered.append(sh)
        all_rows = filtered

    # مرتب‌سازی استاندارد
    if sort_by == "ym_asc":
        all_rows.sort(
            key=lambda s: (s.jalali_year, s.jalali_month, s.service_title_snapshot, s.backup_type_snapshot)
        )
    elif sort_by == "service":
        all_rows.sort(
            key=lambda s: (s.service_title_snapshot, s.jalali_year, s.jalali_month, s.backup_type_snapshot)
        )
    elif sort_by == "days_desc":
        all_rows.sort(key=lambda s: (len(s.days), s.jalali_year, s.jalali_month), reverse=True)
    else:  # ym_desc (پیش‌فرض)
        all_rows.sort(
            key=lambda s: (s.jalali_year, s.jalali_month, s.id),
            reverse=True,
        )

    total_sheets = len(all_rows)
    total_backup_days = sum(len(s.days) for s in all_rows)
    covered_services = len({s.service_id for s in all_rows})

    page_size = max(1, int(page_size))
    total_pages = max(1, math.ceil(total_sheets / page_size)) if total_sheets else 1
    page = max(1, min(int(page), total_pages))
    start_idx = (page - 1) * page_size
    page_items = all_rows[start_idx : start_idx + page_size]

    return {
        "items": page_items,
        "all_filtered": all_rows,
        "total_sheets": total_sheets,
        "total_backup_days": total_backup_days,
        "covered_services": covered_services,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }
