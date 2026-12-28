import pytest
from services import periods, checklist_service as service, review_service, auth_service
from services.master_data_service import ValidationError
from ui.main_window import MainWindow
from ui.checklist_report_dialog import ChecklistReportDialog
from reports.checklist_report import export_excel, export_pdf
from openpyxl import load_workbook


def test_weeks(db, qapp, dialogs):
    for year in (1403, 1404, 1405):
        days = list(periods.thursdays(year))
        assert len(days) in (52, 53)
        assert all(periods.valid(year, d) for d in days)
        assert sum(len(periods.dates(year, q)) for q in periods.QUARTERS) in (365, 366)
    win = MainWindow(auth_service.authenticate(db, "admin", "admin"))
    form = win.tab_checklist.forms[0]
    form.year.setCurrentIndex(form.year.findData(1405))
    form.month.setCurrentIndex(0)
    form.table.item(0, 4).setText("اول")
    form.save()
    owner, y, code = form.loaded
    assert code == days[0]
    assert form.info[-1].text() in form.report().period
    form.month.setCurrentIndex(1)
    assert not form.revision
    form.table.item(0, 4).setText("دوم")
    form.save()
    assert len(service.history(db, owner)) == 2
    assert form._switch(requested=(y, code))
    assert form.values()[0][0] == "اول"
    assert len(review_service.queue(db)) == 40
    with pytest.raises(ValidationError):
        service.load(db, owner, y, code + 1)
    win.close()


def test_restore(db, qapp, dialogs, tmp_path):
    win = MainWindow(auth_service.authenticate(db, "admin", "admin"))
    page = win.tab_checklist
    page.setCurrentIndex(2)
    form = page.restore
    grid = form.table
    assert grid.columnCount() == 8
    for c in (0, 2, 3, 4):
        grid.cellWidget(0, c).setCurrentIndex(1)
    form.save()
    assert form.revision == 1
    owner, year, quarter = form.loaded
    rev, data = service.load(db, *form.loaded)
    assert data["rows"][0][1:] == ["server test bk", "db", "veeam", "موفق", "", "صدقی", "دادخواه"]
    for column in (0, 1, 2, 3, 4, 6, 7):
        row = data["rows"][0]
        old, row[column] = row[column], "غلط"
        with pytest.raises(ValidationError):
            service.save(db, *form.loaded, rev, data)
        row[column] = old
    entries = review_service.queue(db)
    assert len(entries) == 1
    review_service.approve(db, entries)
    report = form.report()
    assert report.signed == (1,)
    dialog = ChecklistReportDialog(form, report)
    assert len(dialog.snapshot().rows) == 1
    export_excel(report, tmp_path/"restore.xlsx")
    book = load_workbook(tmp_path/"restore.xlsx")
    assert book.active["J5"].value == "تأیید شد"
    book.close()
    export_pdf(report, tmp_path/"restore.pdf")
    assert (tmp_path/"restore.pdf").read_bytes().startswith(b"%PDF")
    dialog.close()
    form.month.setCurrentIndex((quarter-20)%4)
    assert not form.revision
    form._switch(requested=(year, quarter))
    assert form.values() == data["rows"]
    form.delete_report()
    assert not review_service.queue(db)
    win.close()


def test_archive_history(db, qapp, dialogs):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QListWidget
    from services.checklist_template import MONTHLY_ITEMS
    data = {"rows": [[""]*7 for _ in MONTHLY_ITEMS], "info": ["مرکز", "", "", ""]}
    data["rows"][0][0] = "قدیمی"
    service.save(db, None, 1404, 2, 0, data)
    win = MainWindow(auth_service.authenticate(db, "admin", "admin"))
    page = win.tab_checklist
    form = page.forms[0]
    def choose():
        dialog = QApplication.activeModalWidget()
        assert dialog.findChild(QListWidget).count() == 1
        dialog.accept()
    QTimer.singleShot(0, choose)
    page.history_button.click()
    assert form.loaded == (None, 1404, 2)
    assert form.values()[0][0] == "قدیمی"
    assert "بایگانی" in form.report().period
    assert form.report().rows[-1][:4] == MONTHLY_ITEMS[-1]
    form.detail.show_row(19)
    assert "رخدادهای ماه" in form.detail.labels[1].text()
    form.month.setCurrentIndex(0)
    assert form.revision == 0
    form.detail.show_row(19)
    assert "رخدادهای هفته" in form.detail.labels[1].text()
    assert service.load(db, None, 1404, 2)[1] == data
    win.close()


def test_annual_positions(db):
    import json
    from database.models import ChecklistForm, ReviewState
    from services.checklist_template import ANNUAL_IDS
    key = "admin/1405/00"
    data = {"info": [""]*4, "rows": [[str(i)] + [""]*6 for i in range(1,29)]}
    db.add(ChecklistForm(key=key, payload=json.dumps(data)))
    db.add(ReviewState(key="C:"+key, version="1", approvals='{"16":"old","17":"valid","25":"valid"}'))
    db.commit()
    rev, shown = service.load(db, None, 1405, 0)
    assert len(shown["rows"]) == 25
    assert tuple(int(r[0]) for r in shown["rows"]) == ANNUAL_IDS
    assert service.review_numbers(db, None, 1405, 0, rev) == (16, 23)
    shown["rows"][15][0] = "ویرایش"
    rev = service.save(db, None, 1405, 0, rev, shown)
    assert service.review_numbers(db, None, 1405, 0, rev) == (23,)
    assert [r.number for r in review_service.queue(db)] == list(ANNUAL_IDS)
    stored = json.loads(db.get(ChecklistForm, key).payload)["rows"]
    assert stored[15][0] == "16" and stored[16][0] == "ویرایش"


def test_weekly_defaults(db, qapp, dialogs):
    win = MainWindow(auth_service.authenticate(db, "admin", "admin"))
    form = win.tab_checklist.forms[0]
    assert not form.dirty and not form.revision
    assert "کابل" in form.report().rows[13][1]
    assert all(r[0] == "منطبق" for r in form.values())
    for field, value in zip(form.info, ("اتاق سرور اصلی", "ساختمان اداری")):
        assert field.text() == value
        field.completer().setCompletionPrefix(value[0])
        assert field.completer().currentCompletion() == value
    form.info[0].setText("مرکز دیگر")
    form.table.item(0,4).setText("نامنطبق")
    form.save()
    form._switch()
    assert form.info[0].text() == "مرکز دیگر" and form.values()[0][0] == "نامنطبق"
    assert "کابل" in review_service.queue(db)[13].details
    win.close()


def test_multi_week_print(db, qapp, dialogs, tmp_path, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QListWidget, QPushButton
    from ui.checklist_report_dialog import weekly_reports
    from services.checklist_template import MONTHLY_ITEMS
    import re
    keys = [(1405, d) for d in periods.thursdays(1405) if d < 1000]
    for year, code in keys:
        service.save(db, None, year, code, 0, service.weekly_defaults(year, code))
    service.save(db, None, 1405, 1, 0, {"rows": [[""]*7 for _ in MONTHLY_ITEMS], "info": [""]*4})
    win = MainWindow(auth_service.authenticate(db, "admin", "admin"))
    page = win.tab_checklist
    form = page.forms[0]
    captured = []
    monkeypatch.setattr("ui.checklist_page.weekly_output",
                        lambda parent, form, selected, action: captured.append((selected, action)))

    def choose():
        dialog = QApplication.activeModalWidget()
        try:
            buttons = {b.text():b for b in dialog.findChildren(QPushButton)}
            items = dialog.findChild(QListWidget)
            items.item(0).setSelected(True)
            items.item(2).setSelected(True)
            buttons["چاپ انتخاب‌ها"].click()
            buttons["انتخاب همه پنجشنبه‌ها"].click()
            buttons["چاپ انتخاب‌ها"].click()
        finally:
            dialog.reject()
    QTimer.singleShot(0, choose)
    page.history_button.click()
    assert captured[0] == ([keys[-1],keys[-3]], "print")
    assert captured[1] == (keys[::-1], "print")
    reports = weekly_reports(form, captured[1][0])
    assert [r.period for r in reports] == [periods.label(*k) for k in keys]
    one, batch = tmp_path/"one.pdf", tmp_path/"all.pdf"
    export_pdf(reports[0], one)
    export_pdf(reports, batch)
    def pages(path):
        return len(re.findall(rb"/Type\s*/Page\b", path.read_bytes()))
    assert pages(one) > 0 and pages(batch) == 39 * pages(one)
    win.close()
