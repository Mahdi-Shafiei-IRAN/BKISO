"""موتور تقویم شمسی (جلالی) مبتنی بر QCalendar داخلی Qt با پشتیبانی دقیق کبیسه."""
from datetime import date, datetime

from PySide6.QtCore import QCalendar, QDate

_CAL = QCalendar(QCalendar.System.Jalali)

MONTH_NAMES = {
    1: "فروردین",
    2: "اردیبهشت",
    3: "خرداد",
    4: "تیر",
    5: "مرداد",
    6: "شهریور",
    7: "مهر",
    8: "آبان",
    9: "آذر",
    10: "دی",
    11: "بهمن",
    12: "اسفند",
}

WEEKDAY_NAMES = [
    "شنبه",
    "یکشنبه",
    "دوشنبه",
    "سه‌شنبه",
    "چهارشنبه",
    "پنجشنبه",
    "جمعه",
]

WEEKDAY_SHORT = ["ش", "ی", "د", "س", "چ", "پ", "ج"]

_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_ASCII_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def calendar() -> QCalendar:
    return _CAL


def to_persian_digits(value) -> str:
    if value is None:
        return ""
    return str(value).translate(_PERSIAN_DIGITS)


def to_ascii_digits(value) -> str:
    if value is None:
        return ""
    return str(value).translate(_ASCII_DIGITS)


def _as_date(d) -> date:
    return d.date() if isinstance(d, datetime) else d


def parts(d) -> tuple[int, int, int]:
    """(سال، ماه، روز) شمسی متناظر با یک تاریخ میلادی."""
    d = _as_date(d)
    p = _CAL.partsFromDate(QDate(d.year, d.month, d.day))
    return p.year, p.month, p.day


def current_jalali_ym() -> tuple[int, int]:
    y, m, _ = parts(date.today())
    return y, m


def current_jalali_year() -> int:
    return parts(date.today())[0]


def is_leap_year(jy: int) -> bool:
    return bool(_CAL.isLeapYear(int(jy)))


def days_in_month(jy: int, jm: int) -> int:
    """تعداد دقیق روزهای ماه شمسی (۳۱، ۳۰ یا ۲۹ روز با احتساب سال کبیسه)."""
    jy, jm = int(jy), int(jm)
    if not (1 <= jm <= 12):
        raise ValueError(f"ماه شمسی نامعتبر است: {jm}")
    count = _CAL.daysInMonth(jm, jy)
    if count <= 0:
        raise ValueError(f"سال یا ماه شمسی نامعتبر است: {jy}/{jm}")
    return int(count)


def to_gregorian(jy: int, jm: int, jd: int) -> date:
    """تبدیل تاریخ شمسی به date میلادی استاندارد پایتون با بررسی اعتبار روز ماه."""
    max_day = days_in_month(jy, jm)
    jd = int(jd)
    if not (1 <= jd <= max_day):
        raise ValueError(f"روز {jd} برای {MONTH_NAMES[int(jm)]} {jy} معتبر نیست (حداکثر {max_day}).")
    qd = _CAL.dateFromParts(int(jy), int(jm), jd)
    if not qd.isValid():
        raise ValueError(f"تاریخ شمسی نامعتبر است: {jy}/{jm}/{jd}")
    return qd.toPython()


def weekday_index(jy: int, jm: int, jd: int) -> int:
    """اندیس روز هفته با شروع از شنبه: شنبه=0، یکشنبه=1، ...، جمعه=6."""
    g = to_gregorian(jy, jm, jd)
    return (g.weekday() + 2) % 7


def weekday_name(jy: int, jm: int, jd: int, short: bool = False) -> str:
    idx = weekday_index(jy, jm, jd)
    return WEEKDAY_SHORT[idx] if short else WEEKDAY_NAMES[idx]


def fmt_ymd(jy: int, jm: int, jd: int, sep: str = "/") -> str:
    return f"{int(jy):04d}{sep}{int(jm):02d}{sep}{int(jd):02d}"


def fmt_ym(jy: int, jm: int, sep: str = "/") -> str:
    return f"{int(jy):04d}{sep}{int(jm):02d}"


def month_name(jm: int) -> str:
    return MONTH_NAMES.get(int(jm), str(jm))


def month_label(jy: int, jm: int, persian_digits: bool = True) -> str:
    txt = f"{month_name(jm)} {int(jy)}"
    return to_persian_digits(txt) if persian_digits else txt


def fmt(d, sep: str = "/", persian_digits: bool = False) -> str:
    if not d:
        return "-"
    y, m, day = parts(d)
    out = fmt_ymd(y, m, day, sep=sep)
    return to_persian_digits(out) if persian_digits else out


def fmt_datetime(dt: datetime, persian_digits: bool = False) -> str:
    if not dt:
        return "-"
    d_txt = fmt(dt.date(), sep="/", persian_digits=False)
    out = f"{d_txt} {dt:%H:%M:%S}"
    return to_persian_digits(out) if persian_digits else out


def now_jalali_str() -> str:
    return fmt_datetime(datetime.now(), persian_digits=False)
