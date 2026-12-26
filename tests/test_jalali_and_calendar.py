"""تست‌های تقویم شمسی، سال کبیسه و ویجت تقویم تیک‌خور ماهانه."""
import pytest

from ui.month_day_grid import JalaliMonthDayGrid
from utils import jalali


def test_jalali_month_lengths_and_leap_years():
    # ۶ ماه اول ۳۱ روزه، ۵ ماه بعدی ۳۰ روزه
    for m in range(1, 7):
        assert jalali.days_in_month(1404, m) == 31
    for m in range(7, 12):
        assert jalali.days_in_month(1404, m) == 30

    # ۱۴۰۳ سال کبیسه است (اسفند ۳۰ روزه) و ۱۴۰۴ غیرکبیسه (اسفند ۲۹ روزه)
    assert jalali.is_leap_year(1403) is True
    assert jalali.days_in_month(1403, 12) == 30

    assert jalali.is_leap_year(1404) is False
    assert jalali.days_in_month(1404, 12) == 29

    # خطا روی روزهای خارج از تقویم ماه
    with pytest.raises(ValueError):
        jalali.to_gregorian(1404, 7, 31)
    with pytest.raises(ValueError):
        jalali.to_gregorian(1404, 12, 30)

    # رفت و برگشت دقیق تبدیل شمسی و میلادی
    g = jalali.to_gregorian(1405, 1, 1)
    assert jalali.parts(g) == (1405, 1, 1)
    assert 0 <= jalali.weekday_index(1405, 1, 1) <= 6


def test_month_day_grid_widget_presets(qapp):
    grid = JalaliMonthDayGrid()
    grid.set_year_month(1404, 12)
    assert grid.max_day() == 29
    assert grid.checked_days() == []

    grid.select_all_days()
    assert len(grid.checked_days()) == 29

    grid.select_except_fridays()
    checked = grid.checked_days()
    assert 24 <= len(checked) <= 25
    for d in checked:
        assert jalali.weekday_index(1404, 12, d) != 6

    grid.select_sat_to_wed()
    for d in grid.checked_days():
        assert jalali.weekday_index(1404, 12, d) in {0, 1, 2, 3, 4}

    grid.clear_all_days()
    assert grid.checked_days() == []

    # تغییر به سال کبیسه ۱۴۰۳ اسفند (۳۰ روزه)
    grid.set_year_month(1403, 12, checked_days=[1, 15, 30])
    assert grid.max_day() == 30
    assert grid.checked_days() == [1, 15, 30]
