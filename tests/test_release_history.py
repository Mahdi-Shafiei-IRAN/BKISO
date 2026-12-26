from datetime import datetime, timedelta

from database.connection import engine
from services import audit_service, update_service
from utils import jalali


def test_history(db, qapp, dialogs):
    from ui.master_data_page import AuditAndSecuritySubPage
    from PySide6.QtWidgets import QMessageBox

    for age in (8, 6, 1, 0):
        event = audit_service.add_audit_event(db, "admin", "CREATE", "SERVICE", str(age))
        event.occurred_at = datetime.now() - timedelta(days=age)
    db.commit()
    assert audit_service.purge_expired() == 1
    page = AuditAndSecuritySubPage(db, "admin")
    page.load_data()
    assert page.table.rowCount() == 3
    page.table.selectRow(0)
    dialogs[1]["question"] = QMessageBox.No
    page._delete_events()
    assert len(audit_service.list_audit_events(db)) == 3
    dialogs[1]["question"] = QMessageBox.Yes
    page._delete_events()
    assert page.table.rowCount() == 2
    page.table.selectAll()
    page._delete_events()
    assert page.table.rowCount() == 0


def test_quick_days(qapp):
    from PySide6.QtWidgets import QPushButton
    from ui.month_day_grid import JalaliMonthDayGrid
    grid = JalaliMonthDayGrid()
    grid.set_year_month(1404, 1)
    for n, label in enumerate(["فقط یکشنبه‌ها", "فقط دوشنبه‌ها"], 1):
        next(b for b in grid.findChildren(QPushButton) if b.text() == label).click()
        assert grid.checked_days() == [d for d in range(1, 32) if jalali.weekday_index(1404, 1, d) == n]


def test_update_roundtrip(db, tmp_path):
    src = tmp_path / "setup.exe"
    src.write_bytes(b"x" * (update_service.CHUNK + 25))
    update_service.publish(engine, str(src), "1.1.0")
    release = update_service.newer_release(engine, "1.0.0")
    assert not update_service.newer_release(engine, "1.1.0")
    dest = tmp_path / "received.exe"
    update_service.download(engine, release, str(dest))
    assert dest.read_bytes() == src.read_bytes()
