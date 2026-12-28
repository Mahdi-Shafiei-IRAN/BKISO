"""Period codes keep legacy 01..12 and annual 00 intact. Weekly uses MMDD."""
from datetime import date, timedelta
from utils import jalali

QUARTERS = {21: "بهار", 22: "تابستان", 23: "پاییز", 24: "زمستان"}
RESTORE = "آزمون ریستور HIS"
HEADERS = ("تاریخ آزمون", "سرور/محیط آزمایشی", "نام بانک اطلاعاتی", "روش/ابزار بازیابی",
           "نتیجه نهایی", "خطا/مغایرت", "اجراکننده", "ناظر")
FIXED = {1: "server test bk", 6: "صدقی", 7: "دادخواه"}
OPTIONS = {2: ("db", "vm", "website", "voip"), 3: ("veeam", "plesk", "sql server"),
           4: ("موفق", "ناموفق", "در انتظار")}


def thursdays(year):
    start = jalali.to_gregorian(year, 1, 1)
    day = start + timedelta(days=(3-start.weekday()) % 7)
    while True:
        y, m, d = jalali.parts(day)
        if y != year:
            break
        yield m*100+d
        day += timedelta(days=7)


def latest():
    today = date.today()
    year, m, d = jalali.parts(today - timedelta(days=(today.weekday()-3) % 7))
    return year, m*100+d


def dates(year, quarter):
    start = (quarter-21)*3+1
    return [jalali.fmt_ymd(year, m, d) for m in range(start, start+3)
            for d in range(1, jalali.days_in_month(year, m)+1)]


def label(year, code):
    if code in QUARTERS:
        return f"{QUARTERS[code]} {year}"
    if code >= 100:
        return "پنجشنبه " + jalali.fmt_ymd(year, *divmod(code, 100))
    if code:
        return "بایگانی ماهانه " + jalali.month_label(year, code)
    return f"سال {year}"


def valid(year, code):
    if 0 <= code <= 12 or code in QUARTERS:
        return True
    m, d = divmod(code, 100)
    return 1 <= m <= 12 and 1 <= d <= jalali.days_in_month(year, m) and jalali.weekday_index(year, m, d) == 5


def valid_test(row, allowed_dates):
    return (len(row) == len(HEADERS) and all(isinstance(v, str) for v in row)
            and (not any(row) or (row[0] in allowed_dates
                 and all(row[i] == v for i, v in FIXED.items())
                 and all(row[i] in options for i, options in OPTIONS.items()))))
