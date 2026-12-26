"""تست یکپارچه رابط کاربری، ذخیره/ویرایش برگه‌های سالیانه، فیلترها و خروجی‌های PDF و Excel."""
import os
import openpyxl

from database.connection import SessionLocal
from reports.excel_exporter import export_report_to_excel
from reports.print_pdf_exporter import export_report_to_pdf
from services import backup_sheet_service as bss
from services import master_data_service as mds
from services import report_service
from ui.main_window import MainWindow


def test_end_to_end_ui_workflow_and_audit_exports(db, qapp, dialogs, tmp_path):
    from database.models import AuthAccount

    admin = db.query(AuthAccount).filter_by(username="admin").first()
    win = MainWindow(admin)

    # ۱. افزودن سرویس جدید از طریق پنل مدیریت مقادیر پایه
    svc_editor = win.tab_master.page_services
    svc_editor.txt_code.setText("SRV-ERP-01")
    svc_editor.txt_title.setText("سامانه یکپارچه ERP")
    svc_editor.save_record()

    # بررسی بروزرسانی خودکار کمبوباکس در تب ثبت گزارش
    logs_page = win.tab_logs
    assert logs_page.cmb_service.count() >= 1
    assert "SRV-ERP-01" in logs_page.cmb_service.currentText()

    # ۲. انتخاب سال ۱۴۰۴، ماه مهر (۳۰ روزه) و تیک زدن روزها در تقویم
    idx_y = logs_page.cmb_year.findData(1404)
    logs_page.cmb_year.setCurrentIndex(idx_y)
    logs_page.cmb_month.setCurrentIndex(6)  # مهر (ماه ۷)
    assert logs_page.month_grid.max_day() == 30

    logs_page.month_grid.set_checked_days([1, 8, 15, 22, 29])
    logs_page.save_current_sheet(advance_next=True)

    # اکنون فرم خودکار به ماه آبان (ماه ۸) رفته است
    assert logs_page.cmb_month.currentData() == 8
    logs_page.month_grid.set_checked_days([2, 9, 16, 23, 30])
    logs_page.save_current_sheet(advance_next=False)

    # ۳. بازگشت به مهر و اطمینان از بارگذاری خودکار تیک‌های قبلی بدون ثبت تکراری
    logs_page.cmb_month.setCurrentIndex(6)
    assert logs_page.month_grid.checked_days() == [1, 8, 15, 22, 29]

    # ویرایش مهر (افزودن روز ۳۰)
    logs_page.month_grid.set_checked_days([1, 8, 15, 22, 29, 30])
    logs_page.save_current_sheet(advance_next=False)

    assert logs_page.table.rowCount() == 2

    # ۴. تولید گزارش ممیزی و بررسی کامل خروجی PDF و Excel
    rep = logs_page. _build_current_audit_report()
    assert rep.total_sheets == 2
    assert rep.total_backup_days == 11  # ۶ روز مهر + ۵ روز آبان

    pdf_file = str(tmp_path / "audit_report.pdf")
    export_report_to_pdf(rep, pdf_file)
    assert os.path.exists(pdf_file)
    with open(pdf_file, "rb") as f:
        header_bytes = f.read(8)
    assert header_bytes.startswith(b"%PDF-")
    assert os.path.getsize(pdf_file) > 1500

    xlsx_file = str(tmp_path / "audit_report.xlsx")
    export_report_to_excel(rep, xlsx_file)
    assert os.path.exists(xlsx_file)

    wb = openpyxl.load_workbook(xlsx_file)
    assert wb.sheetnames == ["ماتریس ماهانه (۱ تا ۳۱)", "ریز روزهای بکاپ", "خلاصه ممیزی دوره"]

    ws_mat = wb["ماتریس ماهانه (۱ تا ۳۱)"]
    assert ws_mat.sheet_view.rightToLeft is True
    assert ws_mat.auto_filter.ref is not None
    # در ماه ۳۰ روزه مهر، ستون روز ۱ (ستون ۹) باید ✓ و ستون روز ۳۱ (ستون ۳۹) باید «—» باشد
    assert ws_mat.cell(row=2, column=9).value == "✓"
    assert ws_mat.cell(row=2, column=39).value == "—"
    assert ws_mat.cell(row=2, column=40).value == 6

    ws_days = wb["ریز روزهای بکاپ"]
    assert ws_days.max_row == 12  # ۱ سرستون + ۱۱ ردیف روز بکاپ

    win.close()


def test_multi_session_concurrent_sheet_operations(db):
    """شبیه‌سازی ثبت از دو نشست دیتابیس جداگانه بدون تداخل داده."""
    svc = mds.save_item(db, "SERVICE", title="سرویس اشتراکی")
    ops = mds.list_items(db, "OPERATOR", active_only=True)
    btypes = mds.list_items(db, "BACKUP_TYPE", active_only=True)
    stypes = mds.list_items(db, "STORAGE_TYPE", active_only=True)

    with SessionLocal() as s1, SessionLocal() as s2:
        bss.save_monthly_sheet(
            s1, svc.id, ops[0].id, btypes[0].id, stypes[0].id, 1405, 1, [1, 2, 3]
        )
        bss.save_monthly_sheet(
            s2, svc.id, ops[1].id, btypes[1].id, stypes[0].id, 1405, 1, [7, 14, 21, 28]
        )

    res = bss.query_sheets(db, jalali_year=1405, month_from=1, month_to=1)
    assert res["total_sheets"] == 2
    assert res["total_backup_days"] == 7

    rep = report_service.build_periodic_audit_report(res["all_filtered"], "فروردین ۱۴۰۵")
    assert rep.total_backup_days == 7
