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
    assert len(review_service.queue(db)) == 2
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
