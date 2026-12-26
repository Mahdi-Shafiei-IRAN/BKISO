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

    from PySide6.QtCore import Qt, QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtTest import QTest
    from ui.periodic_report_dialog import PeriodicReportDialog

    combo = logs_page.cmb_month
    before = combo.currentIndex()
    wheel = QWheelEvent(QPointF(), QPointF(), QPoint(), QPoint(0, -120),
                        Qt.NoButton, Qt.NoModifier, Qt.ScrollUpdate, False)
    qapp.sendEvent(combo, wheel)
    assert combo.currentIndex() == before and not wheel.isAccepted()
    preview = PeriodicReportDialog(rep)
    for table in (logs_page.table, preview.table):
        def click(row):
            pos = table.visualItemRect(table.item(row, 0)).center()
            QTest.mouseClick(table.viewport(), Qt.LeftButton, Qt.NoModifier, pos)
        click(0)
        assert table.item(0, 0).checkState() == Qt.Checked
        if table is logs_page.table:
            assert logs_page._build_current_audit_report().total_sheets == 1
        else:
            assert preview.output_report.total_sheets == 1
            assert len(preview.output_report.day_rows) == rep.matrix_rows[0].total_days
        click(1)
        assert table.select_all.checkState() == Qt.Checked
        click(0)
        assert table.item(0, 0).checkState() == Qt.Unchecked
        assert table.item(1, 0).checkState() == Qt.Checked
        table.select_all.click()
        assert len(table.selectionModel().selectedRows()) == 2
        table.select_all.click()
        assert not table.selectionModel().selectedRows()
    preview.close()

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

    import pytest
    from services.master_data_service import ValidationError
    with pytest.raises(ValidationError):
        bss.delete_monthly_sheets(logs_page.db, [logs_page._all_filtered[0].id, 999999])
    logs_page.refresh_table()
    assert logs_page.table.rowCount() == 2
    logs_page.table.selectAll()
    logs_page.delete_selected_sheet()
    assert logs_page.table.rowCount() == 0

    win.close()


def test_multi_session_concurrent_sheet_operations(db):
    """شبیه‌سازی ثبت از دو نشست دیتابیس جداگانه بدون تداخل داده."""
    svc = mds.save_item(db, "SERVICE", title="سرویس اشتراکی")
    ops = mds.list_items(db, "OPERATOR", active_only=True)
    btypes = mds.list_items(db, "BACKUP_TYPE", active_only=True)
    stypes = mds.list_items(db, "STORAGE_TYPE", active_only=True)

    with SessionLocal() as s1, SessionLocal() as s2:
        s1.info["actor"] = s2.info["actor"] = db.info["actor"]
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


def test_scroll_selection_and_master_batch(db, qapp, dialogs):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from ui.backup_logs_page import BackupLogsPage
    from ui.master_data_page import MasterEntityEditor

    ids = [mds.list_items(db, kind, active_only=True)[0].id
           for kind in ("OPERATOR", "BACKUP_TYPE", "STORAGE_TYPE")]
    for n in range(5):
        svc = mds.save_item(db, "SERVICE", title=f"سرویس {n}")
        for month in range(1, 13):
            bss.save_monthly_sheet(db, svc.id, *ids, 1404, month, [1, 2])
    page = BackupLogsPage(db, "admin")
    page.reset_filters()
    table = page.table
    assert table.rowCount() == 60
    assert not hasattr(page, "btn_next_page")
    page.show()
    qapp.processEvents()
    for row in (0, 59):
        item = table.item(row, 0)
        table.scrollToItem(item)
        qapp.processEvents()
        rect = table.visualItemRect(item)
        assert table.viewport().rect().intersects(rect)
        QTest.mouseClick(table.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())
        assert item.checkState() == Qt.Checked
    report = page._build_current_audit_report()
    assert report.total_sheets == 2 and len(report.day_rows) == 4
    table.select_all.click()
    assert len(table.selectionModel().selectedRows()) == 60
    page.f_month_to.setCurrentIndex(0)
    assert table.rowCount() == 5
    assert not table.selectionModel().selectedRows()
    page.close()

    mds.save_item(db, "SERVICE", title="بدون سابقه")
    editor = MasterEntityEditor(db, "admin", "SERVICE", "سرویس", "", "")
    editor.load_data()
    editor.table.select_all.click()
    assert not editor.btn_save.isEnabled()
    editor.delete_selected()
    assert len(editor.items) == 5
    assert all(not item.is_active for item in editor.items)
    assert editor.btn_save.isEnabled()
    assert bss.query_sheets(db)["total_sheets"] == 60
    editor.close()
