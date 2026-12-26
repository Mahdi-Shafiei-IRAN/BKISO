"""پنجره اصلی سامانه مدیریت گزارش‌های پشتیبان‌گیری (با دو تب اصلی و قابلیت ادغام در شل جامع)."""
from PySide6.QtCore import Qt, QTimer
from services.audit_service import purge_expired
from ui.async_worker import FunctionWorker
from utils.logger import log
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QLineEdit,
    QMessageBox,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from database.connection import SessionLocal, end_read_transaction
from services.access import bind_account, check_session, AccessDenied
from services.auth_service import AuthError, change_my_password
from ui.backup_logs_page import BackupLogsPage
from ui.master_data_page import MasterDataPage
from ui.theme import make_theme_toggle, set_variant
from ui.updater import UpdateChecker
from ui.widgets import apply_responsive_window_bounds


class MainWindow(QMainWindow):
    def __init__(self, auth_account):
        super().__init__()
        self.db_session = SessionLocal()
        actor = bind_account(self.db_session, auth_account)
        self.auth_username = actor.username
        self.is_admin = actor.operator_id is None
        role = "مدیر" if self.is_admin else "کارشناس"
        self.wants_logout = False

        self.setWindowTitle(
            f"سامانه مدیریت گزارش‌های پشتیبان‌گیری (ISO 27001) — {role}: {self.auth_username}"
        )
        apply_responsive_window_bounds(
            self, preferred_w=1280, preferred_h=800, min_w=920, min_h=600, resize=False
        )
        self._setup_ui()
        end_read_transaction(self.db_session)
        self.updater = UpdateChecker(self)
        self.cleanup_timer = QTimer(self)
        self.cleanup_timer.timeout.connect(self._cleanup_history)
        if self.is_admin:
            self.cleanup_timer.start(24 * 60 * 60 * 1000)
            self.cleanup_timer.singleShot(1500, self._cleanup_history)
        self.session_timer = QTimer(self)
        self.session_timer.timeout.connect(self._check_login)
        self.session_timer.start(30000)

    def _check_login(self):
        try:
            check_session(self.db_session)
            end_read_transaction(self.db_session)
        except AccessDenied:
            self.logout()
        except Exception:
            self.db_session.rollback()
            log.exception("Session check failed")

    def _cleanup_history(self):
        if self.isVisible():
            worker = FunctionWorker(purge_expired)
            worker.finished.connect(self._history_cleaned)
            worker.failed.connect(lambda error: log.error("History cleanup failed: %s", error))
            worker.start()

    def _history_cleaned(self, count):
        if count and self.tab_master.page_audit.isVisible():
            self.tab_master.page_audit.load_data()

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()
        self.tabs.tabBar().setUsesScrollButtons(True)
        self.tabs.tabBar().setElideMode(Qt.ElideNone)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        # گوشه چپ تب‌ها: دکمه تغییر تم + خروج از حساب (دقیقاً مشابه ITServiceLog)
        corner = QWidget()
        corner_layout = QHBoxLayout(corner)
        corner_layout.setContentsMargins(6, 4, 6, 4)
        corner_layout.setSpacing(8)

        self.btn_theme = make_theme_toggle()
        corner_layout.addWidget(self.btn_theme)

        if not self.is_admin:
            self.btn_password = QPushButton("تغییر رمز من")
            self.btn_password.clicked.connect(self._change_password)
            corner_layout.addWidget(self.btn_password)

        btn_logout = QPushButton("خروج از حساب")
        set_variant(btn_logout, "danger")
        btn_logout.setCursor(Qt.PointingHandCursor)
        btn_logout.clicked.connect(self.logout)
        corner_layout.addWidget(btn_logout)

        self.tabs.setCornerWidget(corner, Qt.TopLeftCorner)

        # دو تب اصلی برنامه
        self.tab_logs = BackupLogsPage(self.db_session, self.auth_username)
        self.tabs.addTab(self.tab_logs, "ثبت گزارش‌ها و سوابق بکاپ" if self.is_admin else "ثبت و مدیریت گزارش‌های من")
        if self.is_admin:
            self.tab_master = MasterDataPage(self.db_session, self.auth_username)
            self.tab_master.data_changed.connect(self.tab_logs.load_data)
            self.tabs.addTab(self.tab_master, "پنل مدیریت")

        layout.addWidget(self.tabs)

    def _change_password(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(f"تغییر رمز عبور — {self.auth_username}")
        dialog.setMinimumWidth(390)
        form = QFormLayout(dialog)
        current, new, confirm = QLineEdit(), QLineEdit(), QLineEdit()
        for field in (current, new, confirm):
            field.setEchoMode(QLineEdit.Password)
        new.setPlaceholderText("حداقل ۳ کاراکتر")
        form.addRow("رمز فعلی", current)
        form.addRow("رمز جدید", new)
        form.addRow("تکرار رمز جدید", confirm)
        cancel, save = QPushButton("انصراف"), QPushButton("ذخیره رمز")
        cancel.clicked.connect(dialog.reject)
        save.setDefault(True)
        form.addRow(cancel, save)

        def submit():
            try:
                change_my_password(self.db_session, current.text(), new.text(), confirm.text())
            except AuthError as exc:
                QMessageBox.warning(dialog, "تغییر رمز", str(exc))
                return
            except AccessDenied:
                dialog.reject()
                self.logout()
                return
            except Exception:
                QMessageBox.warning(dialog, "خطا", "ذخیره رمز ممکن نشد. دوباره تلاش کنید.")
                return
            dialog.accept()

        save.clicked.connect(submit)
        result = dialog.exec()
        for field in (current, new, confirm):
            field.clear()
        dialog.deleteLater()
        if result == QDialog.Accepted:
            QMessageBox.information(self, "تغییر رمز", "رمز عبور شما تغییر کرد.")

    def _on_tab_changed(self, index: int):
        w = self.tabs.widget(index)
        if w is not None and hasattr(w, "load_data"):
            w.load_data()

    def logout(self):
        self.wants_logout = True
        self.close()

    def closeEvent(self, event):
        self.session_timer.stop()
        self.cleanup_timer.stop()
        try:
            self.db_session.close()
        except Exception:
            pass
        super().closeEvent(event)
