"""دیالوگ پر کردن سریع چند ماه از یک سال با الگوی روزهای هفته (ویژه تکمیل سالیانه)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)
from sqlalchemy.orm import Session

from services import backup_sheet_service as bss
from services.master_data_service import ValidationError
from services.access import AccessDenied
from ui.theme import set_variant
from ui.widgets import apply_responsive_window_bounds
from utils import jalali


class BulkYearPatternDialog(QDialog):
    """امکان اعمال سریع یک الگوی هفتگی روی چند یا تمام ماه‌های یک سال شمسی."""

    def __init__(
        self,
        db_session: Session,
        auth_username: str,
        service_id: int,
        service_label: str,
        operator_id: int,
        operator_label: str,
        backup_type_id: int,
        backup_type_label: str,
        storage_type_id: int,
        storage_type_label: str,
        jalali_year: int,
        parent=None,
    ):
        super().__init__(parent)
        self.db = db_session
        self.auth_username = auth_username
        self.service_id = service_id
        self.operator_id = operator_id
        self.backup_type_id = backup_type_id
        self.storage_type_id = storage_type_id
        self.jalali_year = int(jalali_year)
        self.saved_months_count = 0

        self.setWindowTitle(f"ثبت سریع سالیانه — سال {jalali.to_persian_digits(self.jalali_year)}")
        self.setLayoutDirection(Qt.RightToLeft)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        info = QLabel(
            f"<b>سرویس:</b> {service_label}  |  <b>کارشناس:</b> {operator_label}<br>"
            f"<b>نوع بکاپ:</b> {backup_type_label}  |  <b>نوع بستر:</b> {storage_type_label}  |  "
            f"<b>سال:</b> {jalali.to_persian_digits(self.jalali_year)}"
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        # انتخاب ماه‌های سال
        months_box = QGroupBox("۱. ماه‌های مورد نظر را انتخاب کنید")
        m_layout = QVBoxLayout(months_box)
        m_btns = QHBoxLayout()
        btn_all_m = QPushButton("همه ۱۲ ماه")
        set_variant(btn_all_m, "ghost")
        btn_none_m = QPushButton("هیچ‌کدام")
        set_variant(btn_none_m, "ghost")
        m_btns.addWidget(btn_all_m)
        m_btns.addWidget(btn_none_m)
        m_btns.addStretch()
        m_layout.addLayout(m_btns)

        m_grid = QGridLayout()
        self.month_checks: dict[int, QCheckBox] = {}
        for m in range(1, 13):
            chk = QCheckBox(f"{jalali.to_persian_digits(m)} - {jalali.month_name(m)}")
            chk.setChecked(True)
            self.month_checks[m] = chk
            m_grid.addWidget(chk, (m - 1) // 4, (m - 1) % 4)
        m_layout.addLayout(m_grid)
        layout.addWidget(months_box)

        btn_all_m.clicked.connect(lambda: [c.setChecked(True) for c in self.month_checks.values()])
        btn_none_m.clicked.connect(lambda: [c.setChecked(False) for c in self.month_checks.values()])

        # انتخاب روزهای هفته
        wd_box = QGroupBox("۲. روزهای بکاپ‌گیری در هفته را مشخص کنید")
        w_layout = QVBoxLayout(wd_box)
        w_grid = QGridLayout()
        self.weekday_checks: dict[int, QCheckBox] = {}
        for idx, w_name in enumerate(jalali.WEEKDAY_NAMES):
            chk = QCheckBox(w_name)
            chk.setChecked(idx < 5)  # پیش‌فرض شنبه تا چهارشنبه
            self.weekday_checks[idx] = chk
            w_grid.addWidget(chk, idx // 4, idx % 4)
        w_layout.addLayout(w_grid)
        layout.addWidget(wd_box)

        self.chk_overwrite = QCheckBox(
            "اگر برای ماهی از قبل برگه ثبت شده بود، با این الگو بازنویسی شود"
        )
        self.chk_overwrite.setChecked(False)
        layout.addWidget(self.chk_overwrite)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("انصراف")
        set_variant(btn_cancel, "ghost")
        btn_cancel.clicked.connect(self.reject)

        self.btn_apply = QPushButton("ثبت برگه‌های ماه‌های انتخاب‌شده")
        set_variant(self.btn_apply, "success")
        self.btn_apply.setCursor(Qt.PointingHandCursor)
        self.btn_apply.clicked.connect(self._apply)

        btns.addWidget(btn_cancel)
        btns.addWidget(self.btn_apply)
        layout.addLayout(btns)

        apply_responsive_window_bounds(self, preferred_w=580, preferred_h=480, min_w=460, min_h=400)

    def _apply(self):
        months = [m for m, c in self.month_checks.items() if c.isChecked()]
        weekdays = {idx for idx, c in self.weekday_checks.items() if c.isChecked()}
        if not months:
            QMessageBox.warning(self, "اعتبارسنجی", "حداقل یک ماه را انتخاب کنید.")
            return
        if not weekdays:
            QMessageBox.warning(self, "اعتبارسنجی", "حداقل یک روز هفته را انتخاب کنید.")
            return

        self.btn_apply.setEnabled(False)
        saved = 0
        skipped = 0
        try:
            for jm in months:
                existing = bss.find_sheet(
                    self.db,
                    self.service_id,
                    self.backup_type_id,
                    self.storage_type_id,
                    self.jalali_year,
                    jm,
                    self.operator_id,
                )
                if existing is not None and not self.chk_overwrite.isChecked():
                    skipped += 1
                    continue
                max_d = jalali.days_in_month(self.jalali_year, jm)
                days = [
                    d
                    for d in range(1, max_d + 1)
                    if jalali.weekday_index(self.jalali_year, jm, d) in weekdays
                ]
                if not days:
                    continue
                bss.save_monthly_sheet(
                    self.db,
                    service_id=self.service_id,
                    operator_id=self.operator_id,
                    backup_type_id=self.backup_type_id,
                    storage_type_id=self.storage_type_id,
                    jalali_year=self.jalali_year,
                    jalali_month=jm,
                    checked_days=days,
                    auth_account=self.auth_username,
                )
                saved += 1
            self.saved_months_count = saved
            msg = f"تعداد {saved} برگه ماهانه با موفقیت ثبت شد."
            if skipped:
                msg += f"\n({skipped} ماه که از قبل سابقه داشت بدون تغییر رد شد.)"
            QMessageBox.information(self, "انجام شد", msg)
            self.accept()
        except (ValidationError, AccessDenied) as exc:
            QMessageBox.warning(self, "اعتبارسنجی", str(exc))
        finally:
            self.btn_apply.setEnabled(True)
