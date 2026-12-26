import pytest
from sqlalchemy import inspect
from sqlalchemy.schema import CreateTable
from database.connection import SessionLocal, engine, migrate_sheet_ownership
from database.models import AuthAccount, BackupSheet, OperatorLogin
from services import auth_service as auth, master_data_service as master
from services import backup_sheet_service as sheets, audit_service
from services.access import AccessDenied
from ui.main_window import MainWindow


def setup_sheets(db):
    svc = master.save_item(db, "SERVICE", title="ERP")
    operators = master.list_items(db, "OPERATOR")
    bt = master.list_items(db, "BACKUP_TYPE")[0].id
    st = master.list_items(db, "STORAGE_TYPE")[0].id
    return svc.id, operators[0].id, operators[1].id, bt, st


def test_access_and_owner_isolation(db, qapp, dialogs):
    service, first, second, bt, st = setup_sheets(db)
    original, _ = sheets.save_monthly_sheet(db, service, second, bt, st, 1404, 1, [9])
    auth.set_operator_login(db, first, "operator1", "firstpass", "firstpass")
    auth.set_operator_login(db, second, "operator2", "secondpass", "secondpass")
    assert db.query(AuthAccount).count() == 1
    assert db.get(OperatorLogin, first).password_hash.startswith("$2")
    with pytest.raises(auth.AuthError):
        auth.set_operator_login(db, first, "admin", "firstpass", "firstpass")
    with pytest.raises(auth.AuthError):
        auth.set_operator_login(db, first, "operator2", "firstpass", "firstpass")
    with SessionLocal() as user:
        with pytest.raises(AccessDenied):
            sheets.query_sheets(user)
        with pytest.raises(auth.AuthError):
            auth.authenticate(user, "operator2", "firstpass")
        account = auth.authenticate(user, "operator1", "firstpass")
        assert sheets.get_sheet_by_id(user, original.id) is None
        assert sheets.other_backups_in_month(user, service, 1404, 1) == {}
        assert sheets.find_sheet(user, service, bt, st, 1404, 1, second) is None
        with pytest.raises(master.ValidationError):
            sheets.save_monthly_sheet(user, service, second, bt, st, 1404, 1, [2])
        own, created = sheets.save_monthly_sheet(user, service, first, bt, st, 1404, 1, [4])
        assert created and own.created_by_account == "operator1"
        own, created = sheets.save_monthly_sheet(user, service, first, bt, st, 1404, 1, [5])
        assert not created and own.checked_day_numbers() == [5]
        assert sheets.query_sheets(user, operator_id=second)["total_sheets"] == 0
        with pytest.raises(master.ValidationError):
            sheets.delete_monthly_sheets(user, [own.id, original.id], auth_account="admin")
        assert sheets.query_sheets(user)["total_sheets"] == 1
        assert sheets.query_sheets(db)["total_sheets"] == 2
        for action in (lambda: master.save_item(user, "SERVICE", "x"),
                       lambda: audit_service.list_audit_events(user),
                       lambda: audit_service.purge_events(user, [1]),
                       lambda: auth.set_operator_login(user, second, "other", "otherpass", "otherpass")):
            with pytest.raises(AccessDenied):
                action()
        win = MainWindow(account)
        assert win.tabs.count() == 1 and not hasattr(win, "tab_master")
        page = win.tab_logs
        page.reset_filters()
        assert page.table.rowCount() == 1
        assert not page.cmb_operator.isEnabled() and page.cmb_operator.currentData() == first
        assert not page.f_operator.isEnabled() and page.f_operator.count() == 1
        assert [r.sheet_id for r in page._build_current_audit_report().matrix_rows] == [own.id]
        sheets.delete_monthly_sheet(user, own.id)
        assert sheets.query_sheets(user)["total_sheets"] == 0
        assert sheets.get_sheet_by_id(db, original.id).checked_day_numbers() == [9]
        auth.set_operator_login(db, first, "operator1", "changedpass", "changedpass")
        with pytest.raises(AccessDenied):
            sheets.query_sheets(user)
        win._check_login()
        assert win.wants_logout
        with pytest.raises(auth.AuthError):
            auth.authenticate(user, "operator1", "firstpass")
        auth.authenticate(user, "operator1", "changedpass")
        master.set_item_active(db, "OPERATOR", first, False)
        with pytest.raises(AccessDenied):
            sheets.query_sheets(user)
        with pytest.raises(auth.AuthError):
            auth.authenticate(user, "operator1", "changedpass")


def test_legacy_migration(db):
    assert engine.dialect.name == "sqlite"
    service, first, second, bt, st = setup_sheets(db)
    ddl = str(CreateTable(BackupSheet.__table__).compile(dialect=engine.dialect))
    ddl = ddl.replace("bkiso.", "").replace("service_id, operator_id,", "service_id,")
    ddl = ddl.replace("uq_bk_sheet_owner_ym", "uq_bk_sheet_service_type_storage_ym")
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE bk_backup_sheets")
        conn.exec_driver_sql(ddl)
    legacy, _ = sheets.save_monthly_sheet(db, service, first, bt, st, 1404, 1, [1, 2])
    migrate_sheet_ownership(engine)
    migrate_sheet_ownership(engine)
    assert inspect(engine).get_unique_constraints("bk_backup_sheets")[0]["name"] == "uq_bk_sheet_owner_ym"
    assert sheets.get_sheet_by_id(db, legacy.id).checked_day_numbers() == [1, 2]
    other, created = sheets.save_monthly_sheet(db, service, second, bt, st, 1404, 1, [4])
    assert created and other.id != legacy.id


def test_admin_sets_existing_operator_password_in_panel(db, qapp, dialogs):
    from PySide6.QtWidgets import QLineEdit, QDialog, QPushButton
    from PySide6.QtCore import QTimer
    from ui.login_window import LoginWindow
    from ui.master_data_page import MasterDataPage
    admin = MainWindow(auth.authenticate(db, "admin", "admin"))
    admin.tabs.setCurrentWidget(admin.tab_master)
    editor = admin.tab_master.page_operators
    admin.tab_master.inner_tabs.setCurrentWidget(editor)
    editor.table.selectRow(0)
    owner = editor.items[0].id
    assert editor.btn_login.isEnabled()

    def fill():
        dlg = qapp.activeModalWidget()
        if isinstance(dlg, QDialog):
            fields = dlg.findChildren(QLineEdit)
            for field, value in zip(fields, ["opTest", "samplepass", "samplepass"]):
                field.setText(value)
            next(btn for btn in dlg.findChildren(QPushButton) if btn.text() == "ذخیره دسترسی").click()
            dlg.close()

    QTimer.singleShot(0, fill)
    editor.btn_login.click()
    assert db.get(OperatorLogin, owner).username == "opTest"
    admin.close()
    login = LoginWindow()
    login.txt_username.setText("opTest")
    login.txt_password.setText("samplepass")
    login.check_login()
    win = MainWindow(login.authenticated_account)
    assert win.tab_logs.cmb_operator.currentData() == owner
    with pytest.raises(AccessDenied):
        MasterDataPage(win.db_session, "admin")
    win.close()


def test_yearly_overwrite_is_scoped_to_operator(db, qapp, dialogs):
    from ui.bulk_year_dialog import BulkYearPatternDialog
    service, first, second, bt, st = setup_sheets(db)
    original, _ = sheets.save_monthly_sheet(db, service, second, bt, st, 1404, 1, [9])
    auth.set_operator_login(db, first, "first", "firstpass", "firstpass")
    with SessionLocal() as user:
        auth.authenticate(user, "first", "firstpass")
        dialog = BulkYearPatternDialog(user, "first", service, "ERP", first, "first",
                                       bt, "type", st, "storage", 1404)
        dialog.chk_overwrite.setChecked(True)
        dialog._apply()
        assert dialog.saved_months_count == 12
        assert sheets.query_sheets(user)["total_sheets"] == 12
        assert sheets.query_sheets(db)["total_sheets"] == 13
        assert sheets.get_sheet_by_id(db, original.id).checked_day_numbers() == [9]
        assert all(r.operator_id == first for r in sheets.query_sheets(user)["all_filtered"])
        dialog.close()


def test_self_password_dialog_and_session_isolation(db, qapp, dialogs):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QLineEdit, QPushButton
    from services.access import check_session

    first, second = master.list_items(db, "OPERATOR")[:2]
    auth.set_operator_login(db, first.id, "first", "initialpass", "initialpass")
    auth.set_operator_login(db, second.id, "second", "456", "456")
    with pytest.raises(auth.AuthError):
        auth.change_shared_password(db, "admin", "admin", "123", "123")
    with pytest.raises(AccessDenied):
        auth.change_my_password(db, "admin", "123", "123")
    with SessionLocal() as old:
        account = auth.authenticate(old, "first", "initialpass")
        win = MainWindow(account)
        for args in [("wrong", "123", "123"), ("initialpass", "12", "12"),
                     ("initialpass", "123", "124"), ("initialpass", "initialpass", "initialpass")]:
            with pytest.raises(auth.AuthError):
                auth.change_my_password(win.db_session, *args)

        def fill():
            dlg = qapp.activeModalWidget()
            fields = dlg.findChildren(QLineEdit)
            for field, value in zip(fields, ["initialpass", "123", "123"]):
                field.setText(value)
            next(b for b in dlg.findChildren(QPushButton) if b.text() == "ذخیره رمز").click()
            dlg.close()

        QTimer.singleShot(0, fill)
        win.btn_password.click()
        assert check_session(win.db_session).operator_id == first.id
        with pytest.raises(AccessDenied):
            check_session(old)
        with pytest.raises(auth.AuthError):
            auth.authenticate(old, "first", "initialpass")
        assert auth.authenticate(old, "first", "123").operator_id == first.id
        assert auth.authenticate(old, "second", "456").operator_id == second.id
        win.close()
