"""پنجره ورود به سامانه با حساب مدیر یا کارشناس (هم‌سبک برنامه مرجع ITServiceLog)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from database.connection import SessionLocal
from services.auth_service import AuthError, authenticate
from ui.theme import make_theme_toggle


class LoginWindow(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ورود به سامانه مدیریت گزارش‌های پشتیبان‌گیری")
        self.setMinimumWidth(410)
        self.setMaximumWidth(520)
        self.authenticated_account = None
        self.setup_ui()
        self.adjustSize()
        self.setMinimumHeight(self.sizeHint().height())

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(34, 26, 34, 30)

        top_bar = QHBoxLayout()
        top_bar.addWidget(make_theme_toggle())
        top_bar.addStretch()
        layout.addLayout(top_bar)

        title = QLabel("مدیریت گزارش‌های پشتیبان‌گیری")
        title.setObjectName("PageTitle")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        subtitle = QLabel("با نام کاربری و رمز عبور مدیر یا کارشناس وارد شوید")
        subtitle.setObjectName("Muted")
        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        layout.addSpacing(6)

        self.txt_username = QLineEdit()
        self.txt_username.setPlaceholderText("نام کاربری")
        self.txt_username.setMaxLength(50)
        self.txt_username.setMinimumHeight(38)
        self.txt_username.returnPressed.connect(lambda: self.txt_password.setFocus())
        layout.addWidget(self.txt_username)

        self.txt_password = QLineEdit()
        self.txt_password.setPlaceholderText("رمز عبور")
        self.txt_password.setEchoMode(QLineEdit.Password)
        self.txt_password.setMinimumHeight(38)
        self.txt_password.returnPressed.connect(self.check_login)
        layout.addWidget(self.txt_password)

        layout.addSpacing(6)

        self.btn_login = QPushButton("ورود به سیستم")
        self.btn_login.setMinimumHeight(42)
        self.btn_login.setCursor(Qt.PointingHandCursor)
        self.btn_login.clicked.connect(self.check_login)
        layout.addWidget(self.btn_login)

        layout.addStretch()

    def check_login(self):
        username = self.txt_username.text()
        password = self.txt_password.text()

        self.btn_login.setEnabled(False)
        try:
            with SessionLocal() as db:
                try:
                    account = authenticate(db, username, password)
                except AuthError as exc:
                    QMessageBox.warning(self, "خطای ورود", str(exc))
                    return
                db.expunge(account)
                self.txt_password.clear()
                self.authenticated_account = account
                self.accept()
        finally:
            self.btn_login.setEnabled(True)
