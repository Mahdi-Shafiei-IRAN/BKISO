"""پنجره گزارش تجمیعی دوره‌ای / سالیانه با پیش‌نمایش ماتریس ۳۱ روزه، چاپ، PDF و Excel."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
)

from reports.excel_exporter import default_excel_filename, export_report_to_excel
from reports.print_pdf_exporter import (
    default_pdf_filename,
    export_report_to_pdf,
    print_report_direct,
    show_print_preview,
)
from services.report_service import PeriodicAuditReport, summarize_rows
from ui.async_worker import run_export_task
from ui.theme import set_tone, set_variant, tone_color
from ui.widgets import (
    RtlTableWidget,
    apply_responsive_window_bounds,
    configure_responsive_table,
    fast_populate_table,
    prevent_vertical_crush,
)
from utils import jalali


class PeriodicReportDialog(QDialog):
    """نمایش خلاصه ممیزی دوره و ماتریس ۳۱ روزه همراه با ابزارهای چاپ و خروجی رسمی."""

    def __init__(self, report: PeriodicAuditReport, parent=None):
        super().__init__(parent)
        self.report = self.output_report = report
        self.setWindowTitle("گزارش تجمیعی و ممیزی پشتیبان‌گیری (ISO 27001)")
        self.setLayoutDirection(Qt.RightToLeft)
        self._setup_ui()
        apply_responsive_window_bounds(self, preferred_w=1220, preferred_h=720, min_w=860, min_h=540)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel("گزارش دوره‌ای و ماتریس ۳۱ روزه پشتیبان‌گیری (ویژه ممیزی ISO 27001)")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        sub = QLabel(
            f"بازه گزارش: {jalali.to_persian_digits(self.report.period_label)}   |   "
            f"دامنه فیلتر: {jalali.to_persian_digits(self.report.filter_summary)}   |   "
            f"زمان تهیه: {jalali.to_persian_digits(self.report.generated_at_jalali)}"
        )
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        layout.addWidget(sub)

        # کارت‌های خلاصه
        strip = QHBoxLayout()
        strip.setSpacing(10)
        self.stats = []
        for caption, val, tone in [
            ("تعداد برگه‌های ماهانه", self.report.total_sheets, "primary"),
            ("مجموع کل نوبت‌های بکاپ", self.report.total_backup_days, "success"),
            ("تعداد سرویس‌ها", self.report.unique_services_count, "warning"),
        ]:
            card = QFrame()
            card.setObjectName("Card")
            c_lay = QHBoxLayout(card)
            c_lay.setContentsMargins(14, 8, 14, 8)
            lbl_c = QLabel(caption)
            lbl_c.setObjectName("Muted")
            lbl_v = QLabel(jalali.to_persian_digits(val))
            self.stats.append(lbl_v)
            lbl_v.setObjectName("StatValue")
            set_tone(lbl_v, tone)
            c_lay.addWidget(lbl_c)
            c_lay.addStretch()
            c_lay.addWidget(lbl_v)
            prevent_vertical_crush(card)
            strip.addWidget(card, 1)
        layout.addLayout(strip)

        # پیش‌نمایش جدولی ماتریس ۳۱ روزه
        headers = ["سال و ماه", "سرویس بکاپ", "نوع بکاپ", "بستر", "کارشناس"] + [
            jalali.to_persian_digits(d) for d in range(1, 32)
        ] + ["جمع", "تأیید ناظر"]

        self.table = RtlTableWidget()
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        configure_responsive_table(self.table, min_row_height=32, extra_padding=10)

        hdr = self.table.horizontalHeader()
        hdr.setMinimumSectionSize(26)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        for c in (2, 3, 4, 36, len(headers) - 1):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        for d_col in range(5, 36):
            hdr.setSectionResizeMode(d_col, QHeaderView.Fixed)
            self.table.setColumnWidth(d_col, 28)

        def _fill():
            rows = self.report.matrix_rows
            self.table.setRowCount(len(rows))
            ok_color = QColor(tone_color("success"))
            muted_color = QColor(tone_color("muted"))

            for r_idx, row in enumerate(rows):
                ym_txt = jalali.to_persian_digits(f"{row.month_name} {row.jalali_year}")
                svc_txt = (
                    f"{row.service_code} — {row.service_title}"
                    if row.service_code and row.service_code != "-"
                    else row.service_title
                )
                meta = [
                    (ym_txt, Qt.AlignCenter),
                    (svc_txt, Qt.AlignRight | Qt.AlignVCenter),
                    (row.backup_type, Qt.AlignCenter),
                    (row.storage_type, Qt.AlignCenter),
                    (row.operator_title, Qt.AlignCenter),
                ]
                for c_i, (txt, align) in enumerate(meta):
                    it = QTableWidgetItem(txt)
                    it.setTextAlignment(align)
                    self.table.setItem(r_idx, c_i, it)

                checked_set = set(row.checked_days)
                for d in range(1, 32):
                    col_i = 4 + d
                    if d > row.days_in_month:
                        it = QTableWidgetItem("—")
                        it.setForeground(muted_color)
                    elif d in checked_set:
                        it = QTableWidgetItem("✓")
                        it.setForeground(ok_color)
                    else:
                        it = QTableWidgetItem("")
                    it.setTextAlignment(Qt.AlignCenter)
                    self.table.setItem(r_idx, col_i, it)

                it_sum = QTableWidgetItem(jalali.to_persian_digits(row.total_days))
                it_sum.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(r_idx, 36, it_sum)
                self.table.setItem(r_idx, 37, QTableWidgetItem(row.approval))

        fast_populate_table(self.table, _fill)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.table.selection_control(output=True))
        self.table.itemSelectionChanged.connect(self._selection_changed)

        # دکمه‌های چاپ و خروجی
        btns = QHBoxLayout()
        btns.setSpacing(8)

        btn_preview = QPushButton("پیش‌نمایش چاپ (A4 افقی)")
        btn_preview.setCursor(Qt.PointingHandCursor)
        btn_preview.clicked.connect(lambda: show_print_preview(self.output_report, self))

        btn_print = QPushButton("چاپ مستقیم...")
        set_variant(btn_print, "ghost")
        btn_print.setCursor(Qt.PointingHandCursor)
        btn_print.clicked.connect(lambda: print_report_direct(self.output_report, self))

        btn_pdf = QPushButton("ذخیره فایل PDF")
        btn_pdf.setCursor(Qt.PointingHandCursor)
        btn_pdf.clicked.connect(self._save_pdf)

        btn_excel = QPushButton("ذخیره فایل Excel (سه شیتی)")
        set_variant(btn_excel, "success")
        btn_excel.setCursor(Qt.PointingHandCursor)
        btn_excel.clicked.connect(self._save_excel)

        btn_close = QPushButton("بستن")
        set_variant(btn_close, "ghost")
        btn_close.clicked.connect(self.accept)

        btns.addWidget(btn_preview)
        btns.addWidget(btn_print)
        btns.addWidget(btn_pdf)
        btns.addWidget(btn_excel)
        btns.addStretch()
        btns.addWidget(btn_close)
        layout.addLayout(btns)

    def _selection_changed(self):
        indices = sorted(i.row() for i in self.table.selectionModel().selectedRows())
        rep = self.report
        if indices:
            rep = summarize_rows([rep.matrix_rows[i] for i in indices], rep.period_label,
                                 rep.filter_summary + " | انتخاب دستی", rep.generated_by_account)
        self.output_report = rep
        for label, value in zip(self.stats, (rep.total_sheets, rep.total_backup_days, rep.unique_services_count)):
            label.setText(jalali.to_persian_digits(value))

    def _save_pdf(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "ذخیره فایل PDF ممیزی",
            default_pdf_filename(),
            "PDF Files (*.pdf)",
        )
        if not path:
            return
        report = self.output_report
        run_export_task(self, lambda: export_report_to_pdf(report, path),
                        f"فایل PDF ذخیره شد:\n{path}", "خطا در تولید PDF")

    def _save_excel(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "ذخیره فایل Excel ممیزی",
            default_excel_filename(),
            "Excel Files (*.xlsx)",
        )
        if not path:
            return
        report = self.output_report
        run_export_task(
            self,
            lambda: export_report_to_excel(report, path),
            success_message=f"فایل Excel ممیزی با موفقیت ذخیره شد:\n{path}",
        )
