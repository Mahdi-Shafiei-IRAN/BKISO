"""نقطه ورود اصلی سامانه مدیریت گزارش‌های پشتیبان‌گیری (BKISO)."""
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from database import config
from database.connection import init_db
from ui.async_worker import wait_for_active_workers
from ui.login_window import LoginWindow
from ui.main_window import MainWindow
from ui.theme import theme
from utils.logger import sanitize_error_text


def resource_path(rel: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def main():
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)

    icon_path = resource_path(os.path.join("assets", "app.ico"))
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    theme.apply()

    if getattr(sys, "frozen", False) and not config.is_configured():
        QMessageBox.critical(
            None,
            "پیکربندی سرور یافت نشد",
            "فایل config.json کنار برنامه پیدا نشد یا آدرس دیتابیس (db_url) در آن تنظیم نشده است.\n\n"
            "لطفاً فایل config.json را بررسی کرده یا با مدیر سیستم تماس بگیرید.",
        )
        return

    try:
        init_db()
    except Exception as exc:
        safe_msg = sanitize_error_text(str(exc))[:400]
        QMessageBox.critical(
            None,
            "اتصال به دیتابیس برقرار نشد",
            "امکان اتصال به سرور دیتابیس وجود ندارد. روشن بودن سرور و تنظیمات فایل config.json را بررسی کنید.\n\n"
            "جزئیات فنی:\n" + safe_msg,
        )
        return

    while True:
        login = LoginWindow()
        if login.exec() == QDialog.Accepted:
            window = MainWindow(login.authenticated_account)
            window.showMaximized()
            app.exec()
            if getattr(window, "wants_logout", False):
                continue
            break
        break

    wait_for_active_workers()


if __name__ == "__main__":
    if "--backup" in sys.argv:
        from services.db_backup_service import run_cli

        sys.exit(run_cli(sys.argv[1:]))
    main()
