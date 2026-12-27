"""خروجی Excel رسمی، راست‌به‌چپ، ساختارمند و قابل فیلتر برای ممیزی ISO 27001.

شامل سه شیت استاندارد:
  1. «ماتریس ماهانه (۱ تا ۳۱)» — جدول چک‌لیست ۳۱ روزه با علامت ✓ و AutoFilter
  2. «ریز روزهای بکاپ»         — فهرست ساختارمند روزبه‌روز برای فیلتر و تحلیل ممیز
  3. «خلاصه ممیزی دوره»        — آمار تجمیعی به تفکیک سرویس، نوع بکاپ، بستر، کارشناس و ماه
"""
from datetime import date

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from services.report_service import PeriodicAuditReport
from utils import jalali

HEADER_FILL = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
SECTION_FILL = PatternFill(start_color="DBEAFE", end_color="DBEAFE", fill_type="solid")
CHECK_FILL = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
INVALID_DAY_FILL = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
ZEBRA_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

HEADER_FONT = Font(name="Tahoma", size=10, bold=True, color="FFFFFF")
SECTION_FONT = Font(name="Tahoma", size=10, bold=True, color="1E3A8A")
BODY_FONT = Font(name="Tahoma", size=10, bold=False, color="0F172A")
BOLD_FONT = Font(name="Tahoma", size=10, bold=True, color="0F172A")
CHECK_FONT = Font(name="Tahoma", size=10, bold=True, color="166534")
MUTED_FONT = Font(name="Tahoma", size=9, bold=False, color="64748B")

THIN_SIDE = Side(style="thin", color="CBD5E1")
BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)


def default_excel_filename(jalali_year: int | None = None) -> str:
    if jalali_year:
        return f"Backup_Audit_Report_{jalali_year}.xlsx"
    return f"Backup_Audit_Report_{jalali.fmt(date.today(), sep='-')}.xlsx"


def _init_sheet(wb: openpyxl.Workbook, title: str, headers: list[str], first: bool = False):
    ws = wb.active if first else wb.create_sheet()
    ws.title = title
    ws.sheet_view.rightToLeft = True
    for col_idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=text)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER
    ws.row_dimensions[1].height = 26
    return ws


def export_report_to_excel(report: PeriodicAuditReport, filepath: str) -> str:
    wb = openpyxl.Workbook()

    # ==================================================================
    # شیت ۱: ماتریس ماهانه (روز ۱ تا ۳۱)
    # ==================================================================
    matrix_headers = [
        "ردیف",
        "سال",
        "ماه",
        "کد سرویس",
        "نام سرویس بکاپ",
        "نوع بکاپ",
        "نوع بستر",
        "کارشناس",
    ] + [str(d) for d in range(1, 32)] + ["جمع روزها", "توضیحات", "تأیید ناظر"]

    ws_mat = _init_sheet(wb, "ماتریس ماهانه (۱ تا ۳۱)", matrix_headers, first=True)

    for idx, row in enumerate(report.matrix_rows, start=1):
        excel_row = idx + 1
        checked_set = set(row.checked_days)
        is_zebra = idx % 2 == 0

        meta_vals = [
            idx,
            row.jalali_year,
            row.month_name,
            row.service_code,
            row.service_title,
            row.backup_type,
            row.storage_type,
            row.operator_title,
        ]
        for c_offset, val in enumerate(meta_vals, start=1):
            cell = ws_mat.cell(row=excel_row, column=c_offset, value=val)
            cell.font = BOLD_FONT if c_offset == 5 else BODY_FONT
            cell.alignment = Alignment(
                horizontal="right" if c_offset == 5 else "center",
                vertical="center",
            )
            if is_zebra:
                cell.fill = ZEBRA_FILL
            cell.border = BORDER

        for d in range(1, 32):
            col_num = 8 + d
            cell = ws_mat.cell(row=excel_row, column=col_num)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = BORDER
            if d > row.days_in_month:
                cell.value = "—"
                cell.fill = INVALID_DAY_FILL
                cell.font = MUTED_FONT
            elif d in checked_set:
                cell.value = "✓"
                cell.fill = CHECK_FILL
                cell.font = CHECK_FONT
            else:
                cell.value = ""
                if is_zebra:
                    cell.fill = ZEBRA_FILL
                cell.font = BODY_FONT

        c_sum = ws_mat.cell(row=excel_row, column=40, value=row.total_days)
        c_sum.font = BOLD_FONT
        c_sum.alignment = Alignment(horizontal="center", vertical="center")
        if is_zebra:
            c_sum.fill = ZEBRA_FILL
        c_sum.border = BORDER

        c_note = ws_mat.cell(row=excel_row, column=41, value=row.notes or "-")
        c_note.font = BODY_FONT
        c_note.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
        if is_zebra:
            c_note.fill = ZEBRA_FILL
        c_note.border = BORDER
        mark = ws_mat.cell(row=excel_row, column=42, value=row.approval)
        mark.font = BODY_FONT
        mark.border = BORDER
        ws_mat.row_dimensions[excel_row].height = 22

    widths_mat = {
        1: 7,
        2: 8,
        3: 12,
        4: 14,
        5: 28,
        6: 15,
        7: 15,
        8: 13,
        40: 11,
        41: 28, 42: 18,
    }
    for col_i in range(1, 43):
        ws_mat.column_dimensions[get_column_letter(col_i)].width = widths_mat.get(col_i, 4.2)

    last_mat_row = max(2, len(report.matrix_rows) + 1)
    ws_mat.auto_filter.ref = f"A1:{get_column_letter(len(matrix_headers))}{last_mat_row}"
    ws_mat.freeze_panes = "I2"

    # ==================================================================
    # شیت ۲: ریز روزهای بکاپ (کاملاً ساختارمند و قابل فیلتر)
    # ==================================================================
    day_headers = [
        "ردیف",
        "تاریخ شمسی",
        "سال",
        "ماه",
        "روز",
        "روز هفته",
        "کد سرویس",
        "نام سرویس بکاپ",
        "نوع بکاپ",
        "نوع بستر ذخیره‌سازی",
        "کارشناس",
    ]
    ws_days = _init_sheet(wb, "ریز روزهای بکاپ", day_headers)

    for idx, drow in enumerate(report.day_rows, start=1):
        r_num = idx + 1
        vals = [
            idx,
            drow.jalali_date,
            drow.jalali_year,
            drow.month_name,
            drow.jalali_day,
            drow.weekday_name,
            drow.service_code,
            drow.service_title,
            drow.backup_type,
            drow.storage_type,
            drow.operator_title,
        ]
        for c_num, val in enumerate(vals, start=1):
            c = ws_days.cell(row=r_num, column=c_num, value=val)
            c.font = BODY_FONT
            c.alignment = Alignment(
                horizontal="right" if c_num == 8 else "center",
                vertical="center",
            )
            if idx % 2 == 0:
                c.fill = ZEBRA_FILL
            c.border = BORDER

    day_widths = [8, 14, 8, 12, 7, 13, 14, 30, 16, 18, 14]
    for c_idx, w_val in enumerate(day_widths, start=1):
        ws_days.column_dimensions[get_column_letter(c_idx)].width = w_val

    last_day_row = max(2, len(report.day_rows) + 1)
    ws_days.auto_filter.ref = f"A1:{get_column_letter(len(day_headers))}{last_day_row}"
    ws_days.freeze_panes = "A2"

    # ==================================================================
    # شیت ۳: خلاصه ممیزی دوره
    # ==================================================================
    ws_sum = _init_sheet(wb, "خلاصه ممیزی دوره", ["شرح شاخص / دسته‌بندی", "مقدار / تعداد نوبت بکاپ"])

    summary_rows: list[tuple[str, object, bool]] = [
        ("مشخصات کلی گزارش ممیزی ISO 27001", "", True),
        ("بازه زمانی گزارش", report.period_label, False),
        ("دامنه فیلتر", report.filter_summary, False),
        ("زمان تولید گزارش (شمسی)", report.generated_at_jalali, False),
        ("شناسه حساب", report.generated_by_account, False),
        ("تعداد برگه‌های ماهانه", report.total_sheets, False),
        ("مجموع کل نوبت‌های پشتیبان‌گیری (روزها)", report.total_backup_days, False),
        ("تعداد سرویس‌های پوشش‌داده‌شده", report.unique_services_count, False),
    ]

    for sec_title, pairs in [
        ("تفکیک نوبت‌های بکاپ بر اساس سرویس", report.by_service),
        ("تفکیک نوبت‌های بکاپ بر اساس نوع بکاپ", report.by_backup_type),
        ("تفکیک نوبت‌های بکاپ بر اساس نوع بستر ذخیره‌سازی", report.by_storage_type),
        ("تفکیک نوبت‌های بکاپ بر اساس کارشناس", report.by_operator),
        ("تفکیک نوبت‌های بکاپ بر اساس ماه‌های سال", report.by_month),
    ]:
        summary_rows.append((sec_title, "", True))
        if pairs:
            for k, v in pairs:
                summary_rows.append((k, v, False))
        else:
            summary_rows.append(("بدون رکورد", 0, False))

    for offset, (k_txt, v_val, is_section) in enumerate(summary_rows, start=2):
        c1 = ws_sum.cell(row=offset, column=1, value=k_txt)
        c2 = ws_sum.cell(row=offset, column=2, value=v_val)
        c1.border = BORDER
        c2.border = BORDER
        if is_section:
            c1.fill = SECTION_FILL
            c2.fill = SECTION_FILL
            c1.font = SECTION_FONT
            c2.font = SECTION_FONT
            c1.alignment = Alignment(horizontal="right", vertical="center")
        else:
            c1.font = BODY_FONT
            c2.font = BOLD_FONT
            c1.alignment = Alignment(horizontal="right", vertical="center")
            c2.alignment = Alignment(horizontal="center", vertical="center")
        ws_sum.row_dimensions[offset].height = 22

    ws_sum.column_dimensions["A"].width = 44
    ws_sum.column_dimensions["B"].width = 30

    wb.save(filepath)
    return filepath
