import pytest
from database.connection import SessionLocal
from services import auth_service as auth, checklist_service as service, master_data_service as master
from services.access import AccessDenied
from services.checklist_template import SHEETS
from ui.main_window import MainWindow


def test_permissions_and_forms(db, qapp, dialogs):
    first, second = [x.id for x in master.list_items(db, "OPERATOR")[:2]]
    auth.set_operator_login(db, first, "first", "123", "123")
    admin = MainWindow(auth.authenticate(db, "admin", "admin"))
    admin.tabs.setCurrentWidget(admin.tab_master)
    editor = admin.tab_master.page_operators
    admin.tab_master.inner_tabs.setCurrentWidget(editor)
    with SessionLocal() as user:
        win = MainWindow(auth.authenticate(user, "first", "123"))
        assert win.tab_checklist is None and win.tabs.count() == 1
        with pytest.raises(AccessDenied):
            service.set_access(user, [first], True)
        with pytest.raises(AccessDenied):
            service.load(user, first, 1405, 1)
        editor.table.selectRow(0)
        editor.btn_grant.click()
        assert service.grants(db) == {first}
        win._check_login()
        page = win.tab_checklist
        win.tabs.setCurrentWidget(page)
        assert [page.tabText(i) for i in range(page.count())] == [SHEETS[0]["name"], SHEETS[1]["name"], "آزمون ریستور HIS", SHEETS[2]["name"]]
        monthly, annual = page.forms
        assert monthly.table.rowCount() == 20 and annual.table.rowCount() == 25
        assert len(SHEETS[2]["items"]) == 10
        assert monthly.owner.currentData() == first and not monthly.owner.isEnabled()
        for other in (second, None):
            with pytest.raises(AccessDenied):
                service.load(user, other, 1405, 1)
            with pytest.raises(AccessDenied):
                service.save(user, other, 1405, 1, 0, {})
        monthly.info[0].setText("مرکز آزمایشی")
        monthly.table.item(0, 4).setText("نامنطبق")
        monthly.table.item(0, 5).setText("شواهد")
        monthly.table.item(0, 6).setText("اولویت دوم")
        monthly.table.setCurrentCell(19, 0)
        monthly.table.item(19, 4).setText("منطبق")
        monthly.save_button.click()
        assert monthly.revision == 1
        owner, year, month = monthly.loaded
        rev, data = service.load(db, first, year, month)
        assert data["rows"][0][:3] == ["نامنطبق", "شواهد", "اولویت دوم"]
        assert data["rows"][19][0] == "منطبق"
        assert data["info"][0] == "مرکز آزمایشی"
        assert service.load(db, first, year, month % 12 + 1) == (0, None)
        assert service.load(db, first, year, 0) == (0, None)
        annual.table.item(0, 4).setText("نامرتبط")
        annual.save()
        assert service.load(db, first, year, 0)[1]["rows"][0][0] == "نامرتبط"
        data["info"][0] = "ویرایش مدیر"
        assert service.save(db, first, year, month, rev, data) == 2
        with pytest.raises(master.ValidationError):
            service.save(user, first, year, month, rev, data)
        editor.table.selectRow(0)
        editor.btn_revoke.click()
        assert not service.grants(db)
        with pytest.raises(AccessDenied):
            service.save(user, first, year, month, 2, data)
        win._check_login()
        assert win.tab_checklist is None and win.tabs.count() == 1
        assert service.load(db, first, year, month)[1]["info"][0] == "ویرایش مدیر"
        assert master.usage_count(db, "OPERATOR", first) == 2
        win.close()
    admin.close()



def test_period_switch_and_changed_permission(db, qapp, dialogs):
    from PySide6.QtWidgets import QMessageBox

    win = MainWindow(auth.authenticate(db, "admin", "admin"))
    win.tabs.setCurrentWidget(win.tab_checklist)
    form = win.tab_checklist.forms[0]
    start = form.month.currentIndex()
    form.info[1].setText("اتاق دوم")
    form.table.item(0, 4).setText("اندازه‌گیری شد")
    form.table.item(0, 7).setText("پیگیری")
    form.table.item(0, 8).setText("کارشناس")
    form.table.item(0, 9).setText("۱۴۰۵/۰۵/۰۱")
    form.table.item(0, 10).setText("۱۴۰۵/۰۵/۰۲")
    dialogs[1]["question"] = QMessageBox.No
    form.month.setCurrentIndex((start+1) % 12)
    assert form.month.currentIndex() == start and form.dirty
    form.save()
    assert not form.dirty
    form.month.setCurrentIndex((start+1) % 12)
    assert form.info[1].text() == "ساختمان اداری" and form.table.item(0, 4).text() == "منطبق"
    form.month.setCurrentIndex(start)
    assert form.info[1].text() == "اتاق دوم"
    assert [form.table.item(0, c).text() for c in range(7,11)] == ["پیگیری", "کارشناس", "۱۴۰۵/۰۵/۰۱", "۱۴۰۵/۰۵/۰۲"]
    form.owner.setCurrentIndex(1)
    assert form.table.item(0, 4).text() == "منطبق"
    win.close()


def test_excel_grid_free_text_and_paste(db, qapp, dialogs, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QTableWidgetSelectionRange

    class Clipboard:
        def text(self):
            return "آزمایش شد\tمشاهده اول\tفوری\nدر انتظار\tمشاهده دوم\tکم"

    monkeypatch.setattr(QApplication, "clipboard", staticmethod(Clipboard))
    win = MainWindow(auth.authenticate(db, "admin", "admin"))
    win.tabs.setCurrentWidget(win.tab_checklist)
    win.tab_checklist.mode.setCurrentIndex(1)
    for index, form in enumerate(win.tab_checklist.forms):
        win.tab_checklist.setCurrentIndex(index)
        grid = form.table
        assert grid.columnCount() == 11
        assert tuple(grid.horizontalHeaderItem(i).text() for i in range(11)) == SHEETS[index]["headers"]
        for r in range(grid.rowCount()):
            for c in range(11):
                assert bool(grid.item(r, c).flags() & Qt.ItemIsEditable) == (c >= 4)
                if c >= 4:
                    assert grid.item(r, c).text() == ("منطبق" if c == 4 else "")
        grid.setCurrentCell(0, 4)
        QTest.keyClick(grid, Qt.Key_V, Qt.ControlModifier)
        assert grid.item(0, 4).text() == "آزمایش شد"
        assert grid.item(1, 6).text() == "کم"
        form.save()
        form._switch()
        assert grid.item(0, 6).text() == "فوری"
        assert grid.item(1, 5).text() == "مشاهده دوم"
        grid.setRangeSelected(QTableWidgetSelectionRange(0, 3, 1, 6), True)
        QTest.keyClick(grid, Qt.Key_Delete)
        assert grid.item(0, 3).text() == SHEETS[index]["items"][0][3]
        assert grid.item(1, 6).text() == ""
        form.save()
    win.close()


def test_both_views_and_report(db, qapp, dialogs, tmp_path):
    from openpyxl import load_workbook
    from reports.checklist_report import export_pdf, export_excel
    from ui.checklist_report_dialog import ChecklistReportDialog
    win = MainWindow(auth.authenticate(db, "admin", "admin"))
    page = win.tab_checklist
    win.tabs.setCurrentWidget(page)
    for index, form in enumerate(page.forms):
        page.setCurrentIndex(index)
        assert page.mode.currentIndex() == 0
        form.detail.fields[0].setCurrentText("نیازمند بهبود")
        form.detail.fields[1].setPlainText("شواهد ثبت شده")
        form.detail.fields[2].setCurrentText("عمده")
        page.mode.setCurrentIndex(1)
        assert form.table.item(0, 4).text() == "نیازمند بهبود"
        assert form.table.item(0, 5).text() == "شواهد ثبت شده"
        assert form.table.item(0, 6).text() == "عمده"
        form.table.item(1, 4).setText("مقدار آزاد")
        form.table.item(1, 7).setText("=1+1")
        form.table.setCurrentCell(1, 4)
        draft = form.report()
        assert draft.draft
        page.mode.setCurrentIndex(0)
        assert form.detail.fields[0].currentText() == "مقدار آزاد"
        assert form.report() == draft
        form.save()
        report = form.report()
        assert not report.draft
        dialog = ChecklistReportDialog(form, report)
        assert len(dialog.snapshot().rows) == len(SHEETS[index]["items"])
        dialog.filter.setCurrentIndex(dialog.filter.findData("مقدار آزاد"))
        assert len(dialog.snapshot().rows) == 1
        assert dialog.snapshot().rows[0][0] == 2
        dialog.filter.setCurrentIndex(0)
        dialog.table.selectRow(1)
        selected = dialog.snapshot()
        assert len(selected.rows) == 1
        xlsx = tmp_path / f"rows-{index}.xlsx"
        export_excel(selected, xlsx)
        book = load_workbook(xlsx)
        sheet = book.active
        assert sheet.max_row == 5 and sheet.max_column == 12
        assert sheet["L5"].value == "در انتظار"
        assert sheet["H5"].data_type == "s" and sheet["H5"].value == "=1+1"
        assert sheet["E5"].value == "مقدار آزاد"
        book.close()
        pdf = tmp_path / f"report-{index}.pdf"
        export_pdf(report, pdf)
        assert pdf.read_bytes().startswith(b"%PDF-")
        dialog.close()
    win.close()
