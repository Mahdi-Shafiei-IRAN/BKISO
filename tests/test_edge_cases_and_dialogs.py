"""تست حالت‌های مرزی: گزارش خالی، صفحه‌بندی چندصفحه‌ای PDF، ثبت ۱۲ ماهه سال و دیالوگ‌ها."""
import os
import openpyxl

from database.models import AuthAccount
from reports.excel_exporter import export_report_to_excel
from reports.print_pdf_exporter import export_report_to_pdf
from services import backup_sheet_service as bss
from services import master_data_service as mds
from services import report_service
from ui.bulk_year_dialog import BulkYearPatternDialog
from ui.login_window import LoginWindow
from ui.periodic_report_dialog import PeriodicReportDialog


def test_empty_report_export_and_dialog_no_crash(qapp, tmp_path):
    """گزارش با صفر رکورد نباید خطای تقسیم بر صفر یا کرش در PDF، Excel و دیالوگ بدهد."""
    rep = report_service.build_periodic_audit_report([], "سال ۱۴۰۵ (خالی)")
    assert rep.total_sheets == 0
    assert rep.total_backup_days == 0
    assert rep.unique_services_count == 0

    pdf_path = str(tmp_path / "empty.pdf")
    xlsx_path = str(tmp_path / "empty.xlsx")
    export_report_to_pdf(rep, pdf_path)
    export_report_to_excel(rep, xlsx_path)

    assert os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 1000
    wb = openpyxl.load_workbook(xlsx_path)
    assert len(wb.sheetnames) == 3

    dlg = PeriodicReportDialog(rep)
    assert dlg.table.rowCount() == 0
    dlg.close()


def test_bulk_12_months_and_multipage_pdf_and_zero_secret_leak(db, qapp, dialogs, tmp_path):
    """پر کردن سریع ۱۲ ماه برای ۳ سرویس (۳۶ سطر ماتریس ← چند صفحه A4) و بررسی عدم نشت داده."""
    ops = mds.list_items(db, "OPERATOR", active_only=True)
    btypes = mds.list_items(db, "BACKUP_TYPE", active_only=True)
    stypes = mds.list_items(db, "STORAGE_TYPE", active_only=True)

    services = [
        mds.save_item(db, "SERVICE", title=f"سرویس سازمانی {i}", code=f"SRV-0{i}")
        for i in range(1, 4)
    ]

    for svc in services:
        dlg = BulkYearPatternDialog(
            db,
            auth_username="admin",
            service_id=svc.id,
            service_label=svc.display_label(),
            operator_id=ops[0].id,
            operator_label=ops[0].title,
            backup_type_id=btypes[0].id,
            backup_type_label=btypes[0].title,
            storage_type_id=stypes[0].id,
            storage_type_label=stypes[0].title,
            jalali_year=1404,
        )
        # فقط پنجشنبه‌ها (اندیس ۵) در هر ۱۲ ماه سال ۱۴۰۴
        for idx, chk in dlg.weekday_checks.items():
            chk.setChecked(idx == 5)
        dlg._apply()
        assert dlg.saved_months_count == 12

    res = bss.query_sheets(db, jalali_year=1404, page_size=20, page=1)
    assert res["total_sheets"] == 36
    assert res["total_pages"] == 2
    assert len(res["items"]) == 20

    res_p2 = bss.query_sheets(db, jalali_year=1404, page_size=20, page=2)
    assert len(res_p2["items"]) == 16

    rep = report_service.build_periodic_audit_report(res["all_filtered"], "کل سال ۱۴۰۴")
    assert rep.total_sheets == 36
    assert rep.unique_services_count == 3

    pdf_path = str(tmp_path / "multipage_1404.pdf")
    xlsx_path = str(tmp_path / "multipage_1404.xlsx")
    export_report_to_pdf(rep, pdf_path)
    export_report_to_excel(rep, xlsx_path)

    assert os.path.getsize(pdf_path) > 4000
    wb = openpyxl.load_workbook(xlsx_path)
    ws_mat = wb["ماتریس ماهانه (۱ تا ۳۱)"]
    assert ws_mat.max_row == 37  # ۱ سرستون + ۳۶ سطر ماهانه

    # بررسی عدم وجود هرگونه رشته اتصال یا الگوهای شبکه در کل مقادیر سلول‌های اکسل
    for sname in wb.sheetnames:
        ws = wb[sname]
        for row in ws.iter_rows(values_only=True):
            for cell_val in row:
                txt = str(cell_val or "")
                assert "postgresql" not in txt.lower()
                assert "sqlite" not in txt.lower()
                assert "\\\\" not in txt


def test_login_window_ui_flow(db, qapp, dialogs):
    calls, _ = dialogs
    lw = LoginWindow()
    lw.txt_username.setText("admin")
    lw.txt_password.setText("wrong")
    lw.check_login()
    assert lw.authenticated_account is None
    assert any(kind == "warning" for kind, _ in calls)

    lw.txt_password.setText("admin")
    lw.check_login()
    assert isinstance(lw.authenticated_account, AuthAccount)
    assert lw.authenticated_account.username == "admin"
    lw.close()
