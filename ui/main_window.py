"""پنجره اصلی سامانه مدیریت گزارش‌های پشتیبان‌گیری (با دو تب اصلی و قابلیت ادغام در شل جامع)."""
from PySide6.QtCore import Qt, QTimer
from services.audit_service import purge_expired
from services import checklist_service
from ui.checklist_page import ChecklistPage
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
        self.is_admin = actor.is_admin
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
            if self.is_admin:
                check_session(self.db_session)
            else:
                self._sync_checklist()
            end_read_transaction(self.db_session)
        except AccessDenied:
            self._session_expired = True
            self.wants_logout = True
            self.close()
        except Exception:
            self.db_session.rollback()
            if not self.is_admin:
                self._hide_checklist()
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
            from ui.review_page import ReviewPage
            self.tab_review = ReviewPage(self.db_session)
            self.tabs.addTab(self.tab_review, "صف تأیید")
            self.tabs.addTab(self.tab_master, "پنل مدیریت")

        self.tab_checklist = None
        self._sync_checklist()
        layout.addWidget(self.tabs)

    def _sync_checklist(self):
        if not checklist_service.allowed(self.db_session):
            self._hide_checklist()
        elif self.tab_checklist is None:
            page = ChecklistPage(self.db_session)
            page.denied.connect(self._hide_checklist)
            self.tab_checklist = page
            self.tabs.addTab(page, "چک‌لیست اتاق سرور")
        end_read_transaction(self.db_session)

    def _hide_checklist(self):
        page = self.tab_checklist
        if page is not None:
            self.tab_checklist = None
            self.tabs.removeTab(self.tabs.indexOf(page))
            page.deleteLater()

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
        if isinstance(w, ChecklistPage):
            self._check_login()
            if self.is_admin:
                for form in [*w.forms, w.restore]:
                    form.refresh_owners()
            return
        if w is not None and hasattr(w, "load_data"):
            w.load_data()

    def logout(self):
        self.wants_logout = True
        if not self.close():
            self.wants_logout = False

    def closeEvent(self, event):
        if (not getattr(self, "_session_expired", False) and self.tab_checklist is not None and
                any(f.dirty for f in [*self.tab_checklist.forms, self.tab_checklist.restore])):
            if QMessageBox.question(self, "فرم ذخیره نشده",
                                    "تغییرات چک‌لیست ذخیره نشده است. بدون ذخیره خارج شوید؟",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                event.ignore()
                return
        self.session_timer.stop()
        self.cleanup_timer.stop()
        try:
            self.db_session.close()
        except Exception:
            pass
        super().closeEvent(event)
