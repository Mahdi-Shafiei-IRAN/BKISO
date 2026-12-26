"""ویجت تقویم تیک‌خور ماهانه شمسی (۷ ستونه از شنبه تا جمعه) با تشخیص خودکار سال کبیسه."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from utils import jalali


class JalaliMonthDayGrid(QWidget):
    """نمایش تمام روزهای یک ماه شمسی مشخص (۲۹، ۳۰ یا ۳۱ روز) به صورت خانه‌های تیک‌خور."""

    selection_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        y, m = jalali.current_jalali_ym()
        self._year = y
        self._month = m
        self._max_day = jalali.days_in_month(y, m)
        self._other_hints: dict[int, list[str]] = {}
        self._day_buttons: dict[int, QPushButton] = {}
        self._setup_ui()
        self.set_year_month(y, m)

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        # نوار انتخاب سریع برای پر کردن آسان فرم‌های سالیانه
        quick_bar = QHBoxLayout()
        quick_bar.setSpacing(6)

        quick_lbl = QLabel("انتخاب سریع:")
        quick_lbl.setObjectName("FieldLabel")
        quick_bar.addWidget(quick_lbl)

        presets = [
            ("✓ همه روزها", self.select_all_days),
            ("شنبه تا چهارشنبه", self.select_sat_to_wed),
            ("همه به‌جز جمعه‌ها", self.select_except_fridays),
            ("فقط یکشنبه‌ها", lambda: self.select_specific_weekdays({1})),
            ("فقط دوشنبه‌ها", lambda: self.select_specific_weekdays({2})),
            ("✕ پاک کردن همه", self.clear_all_days),
        ]
        for text, slot in presets:
            btn = QPushButton(text)
            btn.setObjectName("QuickBtn")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(slot)
            quick_bar.addWidget(btn)

        quick_bar.addStretch()

        self.lbl_counter = QLabel("")
        self.lbl_counter.setObjectName("Chip")
        self.lbl_counter.setProperty("tone", "primary")
        quick_bar.addWidget(self.lbl_counter)

        root.addLayout(quick_bar)

        # شبکه تقویمی ۷ ستونه (ستون ۰ در RTL = شنبه ... ستون ۶ = جمعه)
        self.card = QFrame()
        self.card.setObjectName("SubCard")
        self.grid = QGridLayout(self.card)
        self.grid.setContentsMargins(8, 8, 8, 8)
        self.grid.setHorizontalSpacing(6)
        self.grid.setVerticalSpacing(5)

        for col, w_name in enumerate(jalali.WEEKDAY_NAMES):
            hdr = QLabel(w_name)
            hdr.setObjectName("WeekdayHeader")
            hdr.setAlignment(Qt.AlignCenter)
            if col == 6:
                hdr.setProperty("friday", "true")
            self.grid.addWidget(hdr, 0, col)
            self.grid.setColumnStretch(col, 1)

        # پیش‌ساخت ۳۱ دکمه تیک‌خور (جایابی پویا بر اساس سال و ماه انتخاب‌شده)
        for day_num in range(1, 32):
            btn = QPushButton()
            btn.setObjectName("DayTile")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(34)
            btn.setMaximumHeight(42)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            btn.toggled.connect(lambda _checked, d=day_num: self._on_day_toggled(d))
            self._day_buttons[day_num] = btn

        root.addWidget(self.card)

    def year_month(self) -> tuple[int, int]:
        return self._year, self._month

    def max_day(self) -> int:
        return self._max_day

    def set_year_month(
        self,
        jalali_year: int,
        jalali_month: int,
        checked_days: list[int] | set[int] | None = None,
        other_hints: dict[int, list[str]] | None = None,
    ):
        """بازچینی شبکه روزها برای سال و ماه انتخاب‌شده با حفظ یا بارگذاری تیک‌ها."""
        prev_checked = self.checked_days() if checked_days is None else set(checked_days)
        self._year = int(jalali_year)
        self._month = int(jalali_month)
        self._max_day = jalali.days_in_month(self._year, self._month)
        self._other_hints = dict(other_hints or {})

        # جداسازی موقت دکمه‌ها از شبکه قبل از چیدمان ماه جدید
        for btn in self._day_buttons.values():
            self.grid.removeWidget(btn)
            btn.setVisible(False)

        first_weekday = jalali.weekday_index(self._year, self._month, 1)

        for d in range(1, 32):
            btn = self._day_buttons[d]
            btn.blockSignals(True)
            if d <= self._max_day:
                offset = first_weekday + (d - 1)
                row = 1 + (offset // 7)
                col = offset % 7
                is_friday = col == 6
                btn.setProperty("friday", "true" if is_friday else "false")
                btn.setChecked(d in prev_checked)
                self._refresh_button_caption(d)
                btn.style().unpolish(btn)
                btn.style().polish(btn)
                self.grid.addWidget(btn, row, col)
                btn.setVisible(True)
            else:
                btn.setChecked(False)
            btn.blockSignals(False)

        self._update_counter()
        self.selection_changed.emit()

    def set_other_hints(self, other_hints: dict[int, list[str]]):
        self._other_hints = dict(other_hints or {})
        for d in range(1, self._max_day + 1):
            self._refresh_button_caption(d)

    def _refresh_button_caption(self, day_num: int):
        btn = self._day_buttons[day_num]
        num_fa = jalali.to_persian_digits(day_num)
        others = self._other_hints.get(day_num, [])
        dot = " •" if (others and not btn.isChecked()) else ""
        if btn.isChecked():
            btn.setText(f"✓  {num_fa}")
        else:
            btn.setText(f"{num_fa}{dot}")

        w_name = jalali.weekday_name(self._year, self._month, day_num)
        j_str = jalali.to_persian_digits(jalali.fmt_ymd(self._year, self._month, day_num))
        tip = f"{w_name} {j_str}"
        if others:
            tip += "\nسایر بکاپ‌های ثبت‌شده این سرویس در این روز: " + "، ".join(others)
        btn.setToolTip(tip)

    def _on_day_toggled(self, day_num: int):
        self._refresh_button_caption(day_num)
        self._update_counter()
        self.selection_changed.emit()

    def _update_counter(self):
        cnt = len(self.checked_days())
        txt = (
            f"انتخاب‌شده: {jalali.to_persian_digits(cnt)} از "
            f"{jalali.to_persian_digits(self._max_day)} روز "
            f"({jalali.month_label(self._year, self._month)})"
        )
        self.lbl_counter.setText(txt)

    def checked_days(self) -> list[int]:
        return [
            d
            for d in range(1, self._max_day + 1)
            if self._day_buttons[d].isChecked()
        ]

    def set_checked_days(self, days: list[int] | set[int]):
        target = {int(d) for d in (days or ())}
        for d in range(1, self._max_day + 1):
            btn = self._day_buttons[d]
            btn.blockSignals(True)
            btn.setChecked(d in target)
            self._refresh_button_caption(d)
            btn.blockSignals(False)
        self._update_counter()
        self.selection_changed.emit()

    def select_all_days(self):
        self.set_checked_days(range(1, self._max_day + 1))

    def clear_all_days(self):
        self.set_checked_days([])

    def select_specific_weekdays(self, weekday_indices: set[int]):
        days = [
            d
            for d in range(1, self._max_day + 1)
            if jalali.weekday_index(self._year, self._month, d) in weekday_indices
        ]
        self.set_checked_days(days)

    def select_sat_to_wed(self):
        self.select_specific_weekdays({0, 1, 2, 3, 4})

    def select_except_fridays(self):
        self.select_specific_weekdays({0, 1, 2, 3, 4, 5})
