"""دیالوگ نمایش جزئیات کامل یک برگه گزارش بکاپ ماهانه."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
)

from database.models import BackupSheet
from ui.widgets import apply_responsive_window_bounds, prevent_vertical_crush
from utils import jalali


class SheetDetailDialog(QDialog):
    def __init__(self, sheet: BackupSheet, parent=None):
        super().__init__(parent)
        self.setWindowTitle("جزئیات برگه گزارش پشتیبان‌گیری")
        self.setLayoutDirection(Qt.RightToLeft)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        ym_label = jalali.month_label(sheet.jalali_year, sheet.jalali_month)
        hdr = QLabel(f"برگه گزارش بکاپ — {ym_label}")
        hdr.setObjectName("SectionTitle")
        layout.addWidget(hdr)

        card = QFrame()
        card.setObjectName("Card")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(14, 12, 14, 12)
        c_layout.setSpacing(6)

        svc_txt = (
            f"{sheet.service_code_snapshot} — {sheet.service_title_snapshot}"
            if sheet.service_code_snapshot
            else sheet.service_title_snapshot
        )
        days = sheet.checked_day_numbers()
        info_lines = [
            f"<b>سرویس بکاپ:</b> {svc_txt}",
            f"<b>کارشناس انجام‌دهنده:</b> {sheet.operator_title_snapshot}",
            f"<b>نوع بکاپ:</b> {sheet.backup_type_snapshot}",
            f"<b>نوع بستر ذخیره‌سازی:</b> {sheet.storage_type_snapshot}",
            f"<b>سال و ماه:</b> {ym_label}",
            f"<b>تعداد روزهای بکاپ‌گیری در ماه:</b> {jalali.to_persian_digits(len(days))} روز",
            f"<b>حساب ثبت‌کننده:</b> {sheet.created_by_account} | "
            f"<b>زمان ثبت سیستمی:</b> {jalali.to_persian_digits(jalali.fmt_datetime(sheet.created_at))}",
        ]
        for html_line in info_lines:
            lbl = QLabel(html_line)
            lbl.setWordWrap(True)
            lbl.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
            c_layout.addWidget(lbl)
        prevent_vertical_crush(card)
        layout.addWidget(card)

        lbl_days = QLabel("<b>فهرست تاریخ‌های تیک‌خورده در این ماه:</b>")
        layout.addWidget(lbl_days)

        txt_days = QTextEdit()
        txt_days.setReadOnly(True)
        formatted_days = [
            f"• {jalali.weekday_name(sheet.jalali_year, sheet.jalali_month, d)}  "
            f"{jalali.to_persian_digits(jalali.fmt_ymd(sheet.jalali_year, sheet.jalali_month, d))}"
            for d in days
        ]
        txt_days.setPlainText("\n".join(formatted_days) if formatted_days else "روزی ثبت نشده است.")
        layout.addWidget(txt_days, 1)

        if sheet.notes:
            layout.addWidget(QLabel("<b>توضیح ماه:</b>"))
            txt_note = QTextEdit()
            txt_note.setReadOnly(True)
            txt_note.setMaximumHeight(68)
            txt_note.setPlainText(sheet.notes)
            layout.addWidget(txt_note)

        btn_bar = QHBoxLayout()
        btn_bar.addStretch()
        btn_close = QPushButton("بستن")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        btn_bar.addWidget(btn_close)
        layout.addLayout(btn_bar)

        apply_responsive_window_bounds(self, preferred_w=560, preferred_h=560, min_w=420, min_h=420)
