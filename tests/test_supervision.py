import pytest
from database.connection import SessionLocal
from services import auth_service as auth, master_data_service as master
from services import checklist_service as forms, backup_sheet_service as backups, review_service as review
from services.access import AccessDenied, toggle_manager, check_session
from services.checklist_template import SHEETS
from ui.main_window import MainWindow


def test_supervision(db, qapp, dialogs):
    first, other = [r.id for r in master.list_items(db, "OPERATOR")[:2]]
    auth.set_operator_login(db, first, "manager1", "123", "123")
    params = (master.save_item(db, "SERVICE", title="ERP").id, other,
              master.list_items(db, "BACKUP_TYPE")[0].id,
              master.list_items(db, "STORAGE_TYPE")[0].id, 1405, 1)
    sheet, _ = backups.save_monthly_sheet(db, *params, [1])
    payload = {"info": [""]*4, "rows": [["سالم"] + [""]*6 for _ in SHEETS[0]["items"]]}
    forms.save(db, other, 1405, 1, 0, payload)
    initial = review.queue(db)
    with SessionLocal() as user:
        auth.authenticate(user, "manager1", "123")
        with pytest.raises(AccessDenied):
            review.approve(user, initial)
        with pytest.raises(AccessDenied):
            review.queue(user)
        user.rollback()
        toggle_manager(db, first, False)
        with pytest.raises(AccessDenied):
            check_session(user)
        win = MainWindow(auth.authenticate(user, "manager1", "123"))
        assert win.is_admin and win.tab_master and win.tab_checklist
        assert backups.get_sheet_by_id(win.db_session, sheet.id)
        win.tabs.setCurrentWidget(win.tab_review)
        page = win.tab_review
        assert len(page.rows) == 1 + len(payload["rows"])
        page.table.selectRow(next(i for i, r in enumerate(page.rows) if r.key.startswith("C:")))
        page.confirm.click()
        assert forms.review_numbers(db, other, 1405, 1, 1) == (1,)
        page.all.click()
        page.confirm.click()
        assert not page.rows
        assert review.backup_status(db, [sheet])[sheet.id] == "تأیید شد"
        payload["rows"][0][0] = "جدید"
        forms.save(db, other, 1405, 1, 1, payload)
        assert forms.review_numbers(db, other, 1405, 1, 2) == tuple(range(2, len(payload["rows"])+1))
        assert [r.number for r in review.queue(db) if not r.signed] == [1]
        with pytest.raises(ValueError):
            review.approve(win.db_session, initial)
        sheet, _ = backups.save_monthly_sheet(db, *params, [2])
        assert not review.backup_status(db, [sheet])
        toggle_manager(db, first, True)
        with pytest.raises(AccessDenied):
            review.approve(win.db_session, review.queue(db))
        win.close()


@pytest.mark.parametrize("month", [0, 3])
def test_delete_and_recreate(db, month):
    first, other = [r.id for r in master.list_items(db, "OPERATOR")[:2]]
    auth.set_operator_login(db, first, "owner1", "123", "123")
    forms.set_access(db, [first], True)
    payload = {"info": [""]*4, "rows": [[""]*7 for _ in SHEETS[0 if month else 1]["items"]]}
    payload["rows"][0][0] = "سالم"
    key = first, 1405, month
    revision = forms.save(db, *key, 0, payload)
    old = review.queue(db)
    assert len(old) == 1
    review.approve(db, old)
    with SessionLocal() as user:
        auth.authenticate(user, "owner1", "123")
        with pytest.raises(AccessDenied):
            forms.delete(user, other, 1405, month, revision)
        forms.delete(user, *key, revision)
        assert forms.load(user, *key) == (0, None)
        assert not review.queue(db)
        fresh = forms.save(user, *key, 0, payload)
        assert fresh > revision
        assert not forms.review_numbers(user, *key, fresh)
        with pytest.raises(master.ValidationError):
            forms.delete(user, *key, revision)
        with pytest.raises(ValueError):
            review.approve(db, old)
        forms.delete(db, *key, fresh)
        assert not review.queue(db)


def test_delete_button(db, qapp, dialogs):
    win = MainWindow(auth.authenticate(db, "admin", "admin"))
    page = win.tab_checklist
    win.tabs.setCurrentWidget(page)
    for i, form in enumerate(page.forms):
        page.setCurrentIndex(i)
        form.table.item(0, 4).setText("آزمایش")
        form.save()
        assert form.revision
        page.delete_button.click()
        assert not form.revision and form.table.item(0, 4).text() == "منطبق"
    win.close()
