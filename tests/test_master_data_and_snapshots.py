"""تست‌های مدیریت مقادیر پایه، ثبات تاریخی Snapshotها و جلوگیری از حذف اقلام دارای سابقه."""
import pytest

from services import backup_sheet_service as bss
from services import master_data_service as mds
from services.master_data_service import ValidationError


def test_historical_snapshot_immutability_and_delete_protection(db):
    svc = mds.save_item(db, "SERVICE", title="دیتابیس مالی", code="SRV-FIN-01")
    svc_unused = mds.save_item(db, "SERVICE", title="سرویس موقت بدون سابقه", code="SRV-TMP")
    op = mds.list_items(db, "OPERATOR", active_only=True)[0]
    btype = mds.list_items(db, "BACKUP_TYPE", active_only=True)[0]
    stype = mds.list_items(db, "STORAGE_TYPE", active_only=True)[0]

    sheet, created = bss.save_monthly_sheet(
        db,
        service_id=svc.id,
        operator_id=op.id,
        backup_type_id=btype.id,
        storage_type_id=stype.id,
        jalali_year=1405,
        jalali_month=1,
        checked_days=[1, 5, 10, 20],
        auth_account="admin",
    )
    assert created is True
    assert sheet.service_title_snapshot == "دیتابیس مالی"
    assert sheet.operator_title_snapshot == "کارشناس ۱"

    # ۱) سرویس بدون سابقه به راحتی حذف می‌شود
    mds.delete_item(db, "SERVICE", svc_unused.id)

    # ۲) سرویس دارای سابقه به هیچ وجه نباید حذف شود
    with pytest.raises(ValidationError, match="قابل حذف نیست"):
        mds.delete_item(db, "SERVICE", svc.id)

    # ۳) ویرایش عنوان و غیرفعال کردن مقادیر پایه نباید گزارش تاریخی قبلی را تغییر دهد
    mds.save_item(db, "SERVICE", item_id=svc.id, title="دیتابیس مالی نسخه جدید", code="SRV-FIN-02", is_active=False)
    mds.save_item(db, "OPERATOR", item_id=op.id, title="کارشناس ارشد ۱", is_active=False)

    historical = bss.get_sheet_by_id(db, sheet.id)
    assert historical.service_title_snapshot == "دیتابیس مالی"
    assert historical.service_code_snapshot == "SRV-FIN-01"
    assert historical.operator_title_snapshot == "کارشناس ۱"
    assert historical.checked_day_numbers() == [1, 5, 10, 20]

    # ۴) آیتم غیرفعال نباید برای ثبت برگه ماه جدید قابل استفاده باشد
    with pytest.raises(ValidationError, match="غیرفعال"):
        bss.save_monthly_sheet(
            db,
            service_id=svc.id,
            operator_id=op.id,
            backup_type_id=btype.id,
            storage_type_id=stype.id,
            jalali_year=1405,
            jalali_month=2,
            checked_days=[2, 3],
        )
