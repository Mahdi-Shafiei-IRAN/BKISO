"""Report the current period, with optional result filter and row selection."""
from dataclasses import replace
from PySide6.QtPrintSupport import QPrintDialog, QPrintPreviewDialog
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout,
    QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidgetItem, QVBoxLayout)
from database.connection import end_read_transaction
from reports import checklist_report as printing
from services import checklist_service
from services.access import AccessDenied
from ui.async_worker import run_export_task
from ui.widgets import RtlTableWidget, StableComboBox, configure_responsive_table, fast_populate_table
from utils.logger import log


class ChecklistReportDialog(QDialog):
    def __init__(self, form, report):
        super().__init__(form)
        self.form = form
        self.report = report
        self.setWindowTitle("گزارش و چاپ چک‌لیست اتاق سرور")
        self.resize(980, 620)
        layout = QVBoxLayout(self)
        heading = QLabel(report.heading())
        heading.setWordWrap(True)
        layout.addWidget(heading)
        self.table = RtlTableWidget()
        self.table.setColumnCount(6)
        self.columns = (0, 1, 3, 4, 5) if report.restore else (0, 1, 4, 6, 7)
        self.table.setHorizontalHeaderLabels([report.headers[i] for i in self.columns] + ["تأیید ناظر"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        configure_responsive_table(self.table, 48)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        bar = QHBoxLayout()
        bar.addWidget(self.table.selection_control(output=True))
        bar.addStretch()
        self.filter = StableComboBox()
        self.filter.addItem("همه نتایج", None)
        self.filter.addItem("بدون نتیجه", "")
        for value in sorted({r[report.result_index].strip() for r in report.rows if r[report.result_index].strip()}):
            self.filter.addItem(value[:40], value)
        bar.addWidget(QLabel("نتیجه"))
        bar.addWidget(self.filter)
        layout.addLayout(bar)
        layout.addWidget(self.table)
        self.summary = QLabel()
        layout.addWidget(self.summary)
        buttons = QHBoxLayout()
        for title, action in (("پیش‌نمایش چاپ", "preview"), ("چاپ", "print"),
                              ("خروجی PDF", "pdf"), ("خروجی Excel", "xlsx")):
            button = QPushButton(title)
            button.clicked.connect(lambda _, a=action: self.output(a))
            buttons.addWidget(button)
        close = QPushButton("بستن")
        close.clicked.connect(self.reject)
        buttons.addStretch()
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.filter.currentIndexChanged.connect(self.refresh)
        self.table.itemSelectionChanged.connect(self._summary)
        self.refresh()

    def refresh(self):
        target = self.filter.currentData()
        self.filtered = tuple(row for row in self.report.rows if target is None or row[self.report.result_index].strip() == target)
        def fill():
            self.table.setRowCount(len(self.filtered))
            for r, row in enumerate(self.filtered):
                self.table.setItem(r, 5, QTableWidgetItem(self.report.status(row)))
                for c, i in enumerate(self.columns):
                    item = QTableWidgetItem(str(row[i]))
                    item.setToolTip(str(row[i]))
                    self.table.setItem(r, c, item)
        fast_populate_table(self.table, fill)
        self._summary()

    def snapshot(self):
        selected = sorted(i.row() for i in self.table.selectionModel().selectedRows())
        return replace(self.report, rows=tuple(self.filtered[i] for i in selected) or self.filtered)

    def _summary(self):
        self.summary.setText(self.snapshot().summary() + "     |     خروجی شامل تمام ستون‌ها است.")

    def authorize(self):
        db = self.form.db
        try:
            checklist_service.load(db, *self.form.loaded)
        finally:
            end_read_transaction(db)

    def output(self, action):
        report = self.snapshot()
        if not report.rows:
            QMessageBox.information(self, "گزارش", "در این فیلتر ردیفی وجود ندارد.")
            return
        try:
            self.authorize()
            if action in ("pdf", "xlsx"):
                _, year, month = self.form.loaded
                name = f"{'Restore' if report.restore else 'Checklist'}-{year}-{month:02}.{action}"
                path, _ = QFileDialog.getSaveFileName(self, "ذخیره گزارش", name,
                                                      f"{action.upper()} (*.{action})")
                if path:
                    self.authorize()
                    fn = printing.export_pdf if action == "pdf" else printing.export_excel
                    run_export_task(self, lambda: fn(report, path), "گزارش ذخیره شد.")
                return
            printer = printing.new_printer()
            if action == "preview":
                dialog = QPrintPreviewDialog(printer, self)
                dialog.setWindowTitle("پیش‌نمایش چاپ چک‌لیست")
                dialog.resize(1040, 720)
                def paint(device):
                    try:
                        self.authorize()
                        printing.render(report, device)
                    except Exception:
                        dialog.reject()
                        QMessageBox.warning(self, "چاپ", "پیش‌نمایش ممکن نشد. دسترسی و چاپگر را بررسی کنید.")
                dialog.paintRequested.connect(paint)
                dialog.exec()
            elif QPrintDialog(printer, self).exec() == QDialog.Accepted:
                self.authorize()
                printing.render(report, printer)
        except AccessDenied:
            self.reject()
            self.form.denied.emit()
        except Exception:
            log.exception("Checklist output failed")
            QMessageBox.warning(self, "خطا", "تهیه گزارش ممکن نشد.")


def weekly_reports(form, selected):
    from services.checklist_template import SHEETS, weekly_items
    from services.periods import label
    reports = []
    try:
        for (year, code), data, signed in checklist_service.weekly_snapshots(
                form.db, form.owner.currentData(), selected):
            rows = tuple(tuple(base) + tuple(values) for base, values in
                         zip(weekly_items(code, data), data["rows"]))
            reports.append(printing.Report(SHEETS[0]["title"], label(year, code),
                form.owner.currentText(), tuple(data["info"]), SHEETS[0]["headers"], rows, False, signed))
        return reports
    finally:
        end_read_transaction(form.db)


def weekly_output(parent, form, selected, action):
    if not selected:
        return
    try:
        if action == "pdf":
            path, _ = QFileDialog.getSaveFileName(parent, "ذخیره گزارش هفتگی", "Weekly.pdf", "PDF (*.pdf)")
            if path:
                reports = weekly_reports(form, selected)
                run_export_task(parent, lambda: printing.export_pdf(reports, path), "گزارش ذخیره شد.")
            return
        printer = printing.new_printer()
        if action == "preview":
            preview = QPrintPreviewDialog(printer, parent)
            preview.setWindowTitle("پیش‌نمایش گزارش‌های هفتگی")
            preview.resize(1040, 720)

            def paint(device):
                try:
                    printing.render(weekly_reports(form, selected), device)
                except Exception:
                    log.exception("Weekly preview failed")
                    preview.reject()
                    QMessageBox.warning(parent, "چاپ", "پیش‌نمایش ممکن نشد. دسترسی و سوابق را بررسی کنید.")

            preview.paintRequested.connect(paint)
            preview.exec()
        elif QPrintDialog(printer, parent).exec() == QDialog.Accepted:
            printing.render(weekly_reports(form, selected), printer)
    except AccessDenied:
        parent.reject()
        form.denied.emit()
    except Exception:
        log.exception("Weekly printing failed")
        QMessageBox.warning(parent, "گزارش", "چاپ گزارش‌ها ممکن نشد. سوابق و چاپگر را بررسی کنید.")
