"""رندر برداری (Vector QPainter) ماتریس ۳۱ روزه ممیزی ISO 27001 برای چاپ، پیش‌نمایش و PDF.

مزایا:
  • استفاده مستقیم از موتور فونت و شکل‌دهی حروف فارسی ویندوز (Tahoma / Segoe UI)
  • چیدمان ۱۰۰٪ راست‌به‌چپ (ستون اول در سمت راست، روز ۱ تا ۳۱ از راست به چپ، ستون جمع در چپ)
  • سایه‌زنی خودکار روزهای ناموجود ماه (مانند روز ۳۱ در ۶ ماه دوم یا روز ۳۰/۳۱ اسفند غیرکبیسه)
  • صفحه‌بندی خودکار چندصفحه‌ای با تکرار سرستون‌ها و شماره صفحه «صفحه X از Y»
"""
from datetime import date

from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPen
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrintPreviewDialog

from services.report_service import AuditMatrixRow, PeriodicAuditReport
from utils import jalali


def default_pdf_filename(jalali_year: int | None = None) -> str:
    if jalali_year:
        return f"Backup_Audit_Report_{jalali_year}.pdf"
    today_j = jalali.fmt(date.today(), sep="-")
    return f"Backup_Audit_Report_{today_j}.pdf"


def configure_audit_printer(printer: QPrinter) -> None:
    printer.setPageSize(QPageSize(QPageSize.A4))
    printer.setPageOrientation(QPageLayout.Landscape)
    printer.setPageMargins(QMarginsF(10, 10, 10, 10), QPageLayout.Millimeter)


def _rtl_columns(total_width: float) -> list[tuple[str, str, float]]:
    """تعریف ستون‌ها از راست به چپ به نسبت عرض صفحه A4 افقی."""
    fixed_specs = [
        ("idx", "ردیف", 0.030),
        ("ym", "سال و ماه", 0.078),
        ("service", "سرویس بکاپ", 0.118),
        ("btype", "نوع بکاپ", 0.068),
        ("stype", "بستر", 0.064),
        ("op", "کارشناس", 0.058),
        ("review", "تأیید ناظر", 0.057),
    ]
    sum_ratio = 0.038
    used_ratio = sum(r for _, _, r in fixed_specs) + sum_ratio
    day_ratio = (1.0 - used_ratio) / 31.0

    cols: list[tuple[str, str, float]] = []
    for key, title, ratio in fixed_specs:
        cols.append((key, title, total_width * ratio))
    for d in range(1, 32):
        cols.append((f"d{d}", jalali.to_persian_digits(d), total_width * day_ratio))
    cols.append(("total", "جمع", total_width * sum_ratio))
    return cols


def render_report_to_printer(report: PeriodicAuditReport, printer: QPrinter) -> None:
    """رسم کامل گزارش دوره‌ای و جدول ماتریسی ۳۱ روزه روی QPrinter (PDF یا چاپگر فیزیکی)."""
    painter = QPainter()
    if not painter.begin(printer):
        raise RuntimeError("امکان راه‌اندازی موتور چاپ/PDF وجود ندارد.")

    try:
        page_rect = QRectF(printer.pageRect(QPrinter.DevicePixel))
        dpi = float(printer.resolution() or 96.0)
        scale = dpi / 96.0

        def px(val: float) -> float:
            return val * scale

        font_family = "Tahoma"
        f_title = QFont(font_family, 13, QFont.Bold)
        f_sub = QFont(font_family, 8, QFont.Normal)
        f_kpi_val = QFont(font_family, 11, QFont.Bold)
        f_kpi_lbl = QFont(font_family, 8, QFont.Normal)
        f_th = QFont(font_family, 7, QFont.Bold)
        f_th_day = QFont(font_family, 6, QFont.Bold)
        f_td = QFont(font_family, 7, QFont.Normal)
        f_td_bold = QFont(font_family, 7, QFont.Bold)
        f_check = QFont("Segoe UI Symbol", 8, QFont.Bold)
        f_footer = QFont(font_family, 7, QFont.Normal)

        c_navy = QColor("#1E3A8A")
        c_border = QColor("#94A3B8")
        c_border_light = QColor("#CBD5E1")
        c_header_bg = QColor("#1E3A8A")
        c_header_fg = QColor("#FFFFFF")
        c_zebra = QColor("#F8FAFC")
        c_white = QColor("#FFFFFF")
        c_text = QColor("#0F172A")
        c_muted = QColor("#475569")
        c_check_bg = QColor("#DCFCE7")
        c_check_fg = QColor("#166534")
        c_invalid_day = QColor("#E2E8F0")
        c_summary_bg = QColor("#EFF6FF")

        pen_border = QPen(c_border, max(1.0, px(0.8)))
        pen_grid = QPen(c_border_light, max(1.0, px(0.6)))

        w = page_rect.width()
        h = page_rect.height()
        left_x = 0.0
        right_x = w

        header_banner_h = px(52)
        kpi_box_h = px(44)
        table_th_h = px(26)
        row_h = px(23)
        footer_h = px(22)
        gap = px(8)

        # محاسبه ظرفیت سطر در صفحه اول و صفحات بعدی
        avail_p1 = h - (header_banner_h + gap + kpi_box_h + gap + table_th_h + footer_h + px(6))
        avail_pn = h - (px(28) + gap + table_th_h + footer_h + px(6))
        rows_p1 = max(5, int(avail_p1 // row_h))
        rows_pn = max(8, int(avail_pn // row_h))

        rows = list(report.matrix_rows)
        pages: list[list[AuditMatrixRow]] = []
        if not rows:
            pages.append([])
        else:
            pages.append(rows[:rows_p1])
            idx = rows_p1
            while idx < len(rows):
                pages.append(rows[idx : idx + rows_pn])
                idx += rows_pn

        total_pages = len(pages)
        columns = _rtl_columns(w)

        def _draw_rtl_text(rect: QRectF, text: str, font: QFont, color: QColor, align=Qt.AlignCenter):
            painter.setFont(font)
            painter.setPen(color)
            inner = rect.adjusted(px(2), px(1), -px(2), -px(1))
            painter.drawText(inner, align | Qt.TextWordWrap, text)

        global_row_num = 0

        for page_idx, page_rows in enumerate(pages, start=1):
            if page_idx > 1:
                printer.newPage()

            y = 0.0
            if page_idx == 1:
                # سرصفحه رسمی صفحه اول
                banner_rect = QRectF(left_x, y, w, header_banner_h)
                painter.fillRect(banner_rect, c_summary_bg)
                painter.setPen(pen_border)
                painter.drawRect(banner_rect)

                title_rect = QRectF(left_x + px(210), y + px(4), w - px(222), px(24))
                _draw_rtl_text(
                    title_rect,
                    "گزارش رسمی پایش و سوابق پشتیبان‌گیری دوره‌ای (مستندات ممیزی ISO/IEC 27001)",
                    f_title,
                    c_navy,
                    Qt.AlignRight | Qt.AlignVCenter,
                )

                sub_rect = QRectF(left_x + px(210), y + px(28), w - px(222), px(20))
                _draw_rtl_text(
                    sub_rect,
                    f"بازه گزارش: {jalali.to_persian_digits(report.period_label)}   |   "
                    f"دامنه فیلتر: {jalali.to_persian_digits(report.filter_summary)}",
                    f_sub,
                    c_muted,
                    Qt.AlignRight | Qt.AlignVCenter,
                )

                meta_rect = QRectF(left_x + px(8), y + px(6), px(198), header_banner_h - px(12))
                _draw_rtl_text(
                    meta_rect,
                    f"تاریخ تولید: {jalali.to_persian_digits(report.generated_at_jalali)}\n"
                    f"شناسه حساب: {report.generated_by_account}",
                    f_sub,
                    c_muted,
                    Qt.AlignLeft | Qt.AlignVCenter,
                )
                y += header_banner_h + gap

                # نوار کارت‌های خلاصه آماری
                kpis = [
                    ("تعداد برگه‌های ماهانه", jalali.to_persian_digits(report.total_sheets)),
                    ("مجموع کل نوبت‌های بکاپ", jalali.to_persian_digits(report.total_backup_days)),
                    ("تعداد سرویس‌های پوشش‌داده‌شده", jalali.to_persian_digits(report.unique_services_count)),
                    (
                        "تفکیک انواع بکاپ",
                        " ، ".join(
                            f"{k}: {jalali.to_persian_digits(v)}" for k, v in report.by_backup_type[:3]
                        )
                        or "—",
                    ),
                ]
                card_gap = px(8)
                card_w = (w - card_gap * (len(kpis) - 1)) / len(kpis)
                cx = right_x
                for lbl_txt, val_txt in kpis:
                    cx -= card_w
                    crect = QRectF(cx, y, card_w, kpi_box_h)
                    painter.fillRect(crect, c_white)
                    painter.setPen(pen_border)
                    painter.drawRect(crect)
                    _draw_rtl_text(
                        QRectF(cx, y + px(3), card_w, px(16)),
                        lbl_txt,
                        f_kpi_lbl,
                        c_muted,
                        Qt.AlignCenter,
                    )
                    _draw_rtl_text(
                        QRectF(cx, y + px(19), card_w, px(22)),
                        val_txt,
                        f_kpi_val,
                        c_navy,
                        Qt.AlignCenter,
                    )
                    cx -= card_gap
                y += kpi_box_h + gap
            else:
                # سرصفحه فشرده صفحات بعدی
                mini_rect = QRectF(left_x, y, w, px(24))
                _draw_rtl_text(
                    mini_rect,
                    f"ادامه گزارش سوابق پشتیبان‌گیری (ISO 27001) — {jalali.to_persian_digits(report.period_label)}",
                    f_td_bold,
                    c_navy,
                    Qt.AlignRight | Qt.AlignVCenter,
                )
                y += px(24) + gap

            # سرستون جدول ماتریسی ۳۱ روزه (از راست به چپ)
            cur_x = right_x
            for key, title, col_w in columns:
                cur_x -= col_w
                cell_rect = QRectF(cur_x, y, col_w, table_th_h)
                painter.fillRect(cell_rect, c_header_bg)
                painter.setPen(pen_grid)
                painter.drawRect(cell_rect)
                font_use = f_th_day if key.startswith("d") else f_th
                _draw_rtl_text(cell_rect, title, font_use, c_header_fg, Qt.AlignCenter)
            y += table_th_h

            # ردیف‌های ماتریس
            if not page_rows:
                empty_rect = QRectF(left_x, y, w, px(44))
                painter.fillRect(empty_rect, c_white)
                painter.setPen(pen_border)
                painter.drawRect(empty_rect)
                _draw_rtl_text(
                    empty_rect,
                    "در بازه انتخاب‌شده هیچ رکورد پشتیبان‌گیری ثبت نشده است.",
                    f_td_bold,
                    c_muted,
                    Qt.AlignCenter,
                )
            else:
                for r_local, row in enumerate(page_rows):
                    global_row_num += 1
                    bg = c_zebra if (r_local % 2 == 1) else c_white
                    checked_set = set(row.checked_days)
                    svc_name = (
                        f"{row.service_code} - {row.service_title}"
                        if row.service_code and row.service_code != "-"
                        else row.service_title
                    )
                    ym_str = jalali.to_persian_digits(f"{row.month_name} {row.jalali_year}")

                    cur_x = right_x
                    for key, _title, col_w in columns:
                        cur_x -= col_w
                        crect = QRectF(cur_x, y, col_w, row_h)

                        if key.startswith("d"):
                            day_num = int(key[1:])
                            if day_num > row.days_in_month:
                                painter.fillRect(crect, c_invalid_day)
                                painter.setPen(pen_grid)
                                painter.drawRect(crect)
                                _draw_rtl_text(crect, "—", f_th_day, c_muted, Qt.AlignCenter)
                            elif day_num in checked_set:
                                painter.fillRect(crect, c_check_bg)
                                painter.setPen(pen_grid)
                                painter.drawRect(crect)
                                _draw_rtl_text(crect, "✓", f_check, c_check_fg, Qt.AlignCenter)
                            else:
                                painter.fillRect(crect, bg)
                                painter.setPen(pen_grid)
                                painter.drawRect(crect)
                        else:
                            painter.fillRect(crect, bg)
                            painter.setPen(pen_grid)
                            painter.drawRect(crect)
                            if key == "idx":
                                _draw_rtl_text(
                                    crect,
                                    jalali.to_persian_digits(global_row_num),
                                    f_td,
                                    c_text,
                                    Qt.AlignCenter,
                                )
                            elif key == "ym":
                                _draw_rtl_text(crect, ym_str, f_td_bold, c_text, Qt.AlignCenter)
                            elif key == "service":
                                _draw_rtl_text(
                                    crect,
                                    svc_name,
                                    f_td_bold,
                                    c_text,
                                    Qt.AlignRight | Qt.AlignVCenter,
                                )
                            elif key == "btype":
                                _draw_rtl_text(crect, row.backup_type, f_td, c_text, Qt.AlignCenter)
                            elif key == "stype":
                                _draw_rtl_text(crect, row.storage_type, f_td, c_text, Qt.AlignCenter)
                            elif key == "review":
                                _draw_rtl_text(crect, row.approval, f_td, c_text, Qt.AlignCenter)
                            elif key == "op":
                                _draw_rtl_text(crect, row.operator_title, f_td, c_text, Qt.AlignCenter)
                            elif key == "total":
                                _draw_rtl_text(
                                    crect,
                                    jalali.to_persian_digits(row.total_days),
                                    f_td_bold,
                                    c_navy,
                                    Qt.AlignCenter,
                                )
                    y += row_h

            # پاورقی صفحه
            foot_y = h - footer_h
            painter.setPen(pen_grid)
            painter.drawLine(QRectF(left_x, foot_y, w, 1).topLeft(), QRectF(left_x, foot_y, w, 1).topRight())

            _draw_rtl_text(
                QRectF(left_x + px(160), foot_y + px(2), w - px(164), footer_h - px(2)),
                "راهنما: علامت (✓) بیانگر انجام عملیات پشتیبان‌گیری در روز مربوطه و علامت (—) بیانگر روزهای خارج از تقویم ماه است.",
                f_footer,
                c_muted,
                Qt.AlignRight | Qt.AlignVCenter,
            )
            _draw_rtl_text(
                QRectF(left_x, foot_y + px(2), px(155), footer_h - px(2)),
                f"صفحه {jalali.to_persian_digits(page_idx)} از {jalali.to_persian_digits(total_pages)}",
                f_footer,
                c_muted,
                Qt.AlignLeft | Qt.AlignVCenter,
            )
    finally:
        painter.end()


def export_report_to_pdf(report: PeriodicAuditReport, filepath: str) -> str:
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(filepath)
    configure_audit_printer(printer)
    render_report_to_printer(report, printer)
    return filepath


def show_print_preview(report: PeriodicAuditReport, parent=None) -> None:
    printer = QPrinter(QPrinter.HighResolution)
    configure_audit_printer(printer)
    preview = QPrintPreviewDialog(printer, parent)
    preview.setWindowTitle("پیش‌نمایش چاپ گزارش ممیزی پشتیبان‌گیری (ISO 27001)")
    preview.setLayoutDirection(Qt.RightToLeft)
    preview.resize(1160, 760)
    preview.paintRequested.connect(lambda p: render_report_to_printer(report, p))
    preview.exec()


def print_report_direct(report: PeriodicAuditReport, parent=None) -> bool:
    printer = QPrinter(QPrinter.HighResolution)
    configure_audit_printer(printer)
    dlg = QPrintDialog(printer, parent)
    dlg.setWindowTitle("چاپ گزارش ممیزی پشتیبان‌گیری")
    if dlg.exec() == QPrintDialog.Accepted:
        render_report_to_printer(report, printer)
        return True
    return False
