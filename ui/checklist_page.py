"""فرم‌های دوره‌ای اتاق سرور و راهنمای تکمیل."""
import csv
import io
from pathlib import Path
import sys
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QColor, QKeySequence
from PySide6.QtWidgets import (
    QFormLayout, QPlainTextEdit, QScrollArea, QSplitter, QStackedWidget,
    QAbstractItemView, QApplication, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QTabWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from database.connection import end_read_transaction
from services import checklist_service as service, master_data_service as master
from services.access import AccessDenied, principal
from services.checklist_template import SHEETS, WEEKLY_DEFAULTS, weekly_items
from services import periods
from ui.restore_grid import RestoreGrid
from PySide6.QtWidgets import QDialog, QListWidget, QCompleter
from reports.checklist_report import Report
from ui.checklist_report_dialog import ChecklistReportDialog, weekly_output
from ui.theme import set_variant
from ui.widgets import StableComboBox, configure_responsive_table
from utils import jalali
from utils.logger import log


def band(text, title=False):
    widget = QLabel(text)
    widget.setWordWrap(True)
    widget.setTextFormat(Qt.PlainText)
    widget.setAlignment(Qt.AlignCenter)
    widget.setStyleSheet(
        "background:#17365D;color:white;font-size:17px;font-weight:bold;padding:7px;"
        if title else "background:#D9EAF7;color:#17365D;padding:6px;")
    return widget


class SheetGrid(QTableWidget):
    def __init__(self, rows, columns):
        super().__init__(rows, columns)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setSelectionMode(QAbstractItemView.ContiguousSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setWordWrap(True)
        self.setShowGrid(True)
        self.setAlternatingRowColors(True)
        self.verticalHeader().hide()
        configure_responsive_table(self, 50)
        self.setStyleSheet("""
            QTableWidget {background:white; alternate-background-color:#F3F6FA;
                color:#17324c; gridline-color:#afc3d6; border:1px solid #afc3d6;
                selection-background-color:#c3e4ff;selection-color:#102c45;}
            QTableWidget::item {padding:5px;}
            QTableWidget::item:focus {border:2px solid #008866;}
            QHeaderView::section {background:#1F4E78;color:white;padding:7px 3px;
                border:1px solid #6786a3;font-weight:bold;}
            QLineEdit {background:white;color:#162f49;selection-color:white;
                selection-background-color:#1F4E78;padding:2px;border:2px solid #008866;}
        """)
        self.fit_timer = QTimer(self)
        self.fit_timer.setSingleShot(True)
        self.fit_timer.timeout.connect(self.resizeRowsToContents)
        self.horizontalHeader().sectionResized.connect(lambda *_: self.fit_timer.start(100))
        self.itemChanged.connect(lambda *_: self.fit_timer.start(100))

    def put(self, row, column, value, editable=False):
        item = QTableWidgetItem(str(value))
        if not editable:
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            item.setToolTip(str(value))
        item.setTextAlignment(Qt.AlignVCenter | Qt.AlignRight | Qt.AlignAbsolute)
        self.setItem(row, column, item)

    def keyPressEvent(self, event):
        ranges = self.selectedRanges()
        if not ranges:
            return super().keyPressEvent(event)
        area = ranges[0]
        if event.matches(QKeySequence.Copy):
            text = io.StringIO()
            writer = csv.writer(text, delimiter=chr(9))
            for r in range(area.topRow(), area.bottomRow()+1):
                writer.writerow([self.item(r,c).text() for c in range(area.leftColumn(), area.rightColumn()+1)])
            QApplication.clipboard().setText(text.getvalue())
        elif event.matches(QKeySequence.Paste):
            values = list(csv.reader(io.StringIO(QApplication.clipboard().text()), delimiter=chr(9)))
            top, left = area.topRow(), area.leftColumn()
            if top+len(values) > self.rowCount() or any(left+len(line) > self.columnCount() for line in values):
                QMessageBox.warning(self, "جای‌گذاری", "محدوده از جدول خارج می‌شود.")
                return
            for r, line in enumerate(values, top):
                for c, value in enumerate(line, left):
                    if self.item(r,c).flags() & Qt.ItemIsEditable:
                        self.item(r,c).setText(value)
        elif event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            for item in self.selectedItems():
                if item.flags() & Qt.ItemIsEditable:
                    item.setText("")
        else:
            super().keyPressEvent(event)


class DetailView(QSplitter):
    """Edit the same cells as the grid, one control at a time."""
    def __init__(self, form):
        super().__init__(Qt.Horizontal)
        self.form = form
        self.loading = False
        t = form.template
        self.listing = QTableWidget(len(t["items"]), 3)
        self.listing.setHorizontalHeaderLabels([t["headers"][i] for i in (0, 1, 4)])
        self.listing.setSelectionMode(QAbstractItemView.SingleSelection)
        self.listing.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.listing.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.listing.verticalHeader().hide()
        self.listing.setAlternatingRowColors(True)
        configure_responsive_table(self.listing, 54)
        header = self.listing.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        self.listing.setColumnWidth(2, 130)
        for r, (number, title, _, _) in enumerate(t["items"]):
            for col, value in enumerate((jalali.to_persian_digits(number), title, "")):
                self.listing.setItem(r, col, QTableWidgetItem(value))
        self.addWidget(self.listing)
        content = QWidget()
        layout = QVBoxLayout(content)
        self.labels = []
        for i in (1, 2, 3):
            if i != 1:
                layout.addWidget(QLabel(t["headers"][i]))
            label = QLabel()
            label.setWordWrap(True)
            label.setObjectName("StatValue" if i == 1 else "FieldLabel")
            layout.addWidget(label)
            self.labels.append(label)
        inputs = QFormLayout()
        self.fields = []
        for i, name in enumerate(t["headers"][4:]):
            if i in (0, 2):
                field = StableComboBox()
                field.setEditable(True)
                field.setInsertPolicy(StableComboBox.NoInsert)
                field.addItems(["", "منطبق", "نامنطبق", "نیازمند بهبود", "نامرتبط"]
                               if i == 0 else ["", "بحرانی", "عمده", "جزئی"])
                signal = field.currentTextChanged
            elif i in (1, 3):
                field = QPlainTextEdit()
                field.setFixedHeight(68)
                signal = field.textChanged
            else:
                field = QLineEdit()
                signal = field.textChanged
            signal.connect(lambda *_, col=i: self.write_cell(col))
            inputs.addRow(name, field)
            self.fields.append(field)
        layout.addLayout(inputs)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        self.addWidget(scroll)
        self.setSizes([420, 620])
        self.listing.currentCellChanged.connect(self.show_row)

    def write_cell(self, col):
        r = self.listing.currentRow()
        if self.loading or r < 0:
            return
        f = self.fields[col]
        value = (f.currentText() if isinstance(f, StableComboBox) else
                 f.toPlainText() if isinstance(f, QPlainTextEdit) else f.text())
        self.form.table.item(r, 4+col).setText(value)
        if col == 0:
            self.listing.item(r, 2).setText(value)

    def refresh(self, row):
        for r in range(self.listing.rowCount()):
            self.listing.item(r, 2).setText(self.form.table.item(r, 4).text())
        self.listing.setCurrentCell(row, 0)
        self.show_row(row)

    def show_row(self, row, *_):
        if row < 0:
            return
        self.loading = True
        for column, label in enumerate(self.labels, 1):
            label.setText(self.form.table.item(row, column).text())
        for col, field in enumerate(self.fields, 4):
            value = self.form.table.item(row, col).text()
            if isinstance(field, StableComboBox):
                field.setCurrentText(value)
            elif isinstance(field, QPlainTextEdit):
                field.setPlainText(value)
            else:
                field.setText(value)
        self.loading = False


class PeriodForm(QWidget):
    denied = Signal()

    def __init__(self, db, index):
        super().__init__()
        self.db = db
        self.kind = index
        self.template = t = SHEETS[index] if index < 2 else {
            "title": periods.RESTORE, "note": "هر سه ماه یک بار • هر ردیف یک آزمون است. برای پاک کردن ردیف، مقادیر انتخابی و مغایرت را خالی کنید."}
        self.busy = True
        self.dirty = False
        self.loaded = None
        self.revision = 0
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        year, month = jalali.current_jalali_ym()
        if index == 0:
            year, month = periods.latest()
        self.owner = StableComboBox()
        self.year = StableComboBox()
        self.month = StableComboBox()
        for y in range(1460, 1379, -1):
            self.year.addItem(jalali.to_persian_digits(y), y)
        self.year.setCurrentIndex(self.year.findData(year))
        if index == 0:
            self._weeks(year, month)
        elif index == 2:
            for code, title in periods.QUARTERS.items():
                self.month.addItem(title, code)
            self.month.setCurrentIndex((month-1)//3)
        else:
            self.month.addItem("سالانه", 0)
        self.selectors = (self.owner, self.year, self.month)
        for text, combo in zip(("مالک فرم", "سال", "دوره"), self.selectors):
            bar.addWidget(QLabel(text))
            combo.setMinimumWidth(132 if combo is self.month and not index else 72)
            bar.addWidget(combo, 2 if combo is self.owner or combo is self.month else 1)
            combo.currentIndexChanged.connect(self._switch)
        self.owner.setEnabled(principal(db).is_admin)
        self.month.setEnabled(index != 1)
        self.status = QLabel()
        bar.addWidget(self.status)
        refresh = QPushButton("بازخوانی")
        refresh.clicked.connect(self._switch)
        bar.addWidget(refresh)
        self.save_button = QPushButton("ذخیره فرم")
        set_variant(self.save_button, "success")
        self.save_button.clicked.connect(self.save)
        bar.addWidget(self.save_button)
        self.report_button = QPushButton("گزارش و چاپ")
        self.report_button.clicked.connect(self.open_report)
        bar.addWidget(self.report_button)
        layout.addLayout(bar)
        self.title_band = band(t["title"], True)
        self.note_band = band(t["note"])
        layout.addWidget(self.title_band)
        layout.addWidget(self.note_band)
        if index == 2:
            self.info = []
            self.table = RestoreGrid(self._changed)
            layout.addWidget(self.table, 1)
            self.refresh_owners()
            self.busy = False
            self._switch()
            return
        info = QHBoxLayout()
        self.info = []
        for name in ("نام مرکز", "محل استقرار", "ارزیاب", "تاریخ"):
            edit = QLineEdit()
            if name == "تاریخ":
                edit.setPlaceholderText("سال/ماه/روز")
            if index == 0 and len(self.info) < 2:
                completer = QCompleter([WEEKLY_DEFAULTS[len(self.info)]], edit)
                completer.setCompletionMode(QCompleter.InlineCompletion)
                edit.setCompleter(completer)
            edit.textChanged.connect(self._changed)
            info.addWidget(QLabel(name))
            info.addWidget(edit, 1)
            self.info.append(edit)
        layout.addLayout(info)

        self.table = SheetGrid(len(t["items"]), len(t["headers"]))
        self.table.setHorizontalHeaderLabels(t["headers"])
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed |
                                   QAbstractItemView.AnyKeyPressed | QAbstractItemView.SelectedClicked)
        for col, width in enumerate((55, 170, 335, 280, 130, 230, 115, 215, 145, 130, 130)):
            self.table.setColumnWidth(col, width)
        for r, row in enumerate(t["items"]):
            for c, text in enumerate(row):
                self.table.put(r, c, jalali.to_persian_digits(text) if c == 0 else text)
            for c in range(4, 11):
                self.table.put(r, c, "", editable=True)
        self.table.itemChanged.connect(self._changed)
        self.views = QStackedWidget()
        self.detail = DetailView(self)
        self.views.addWidget(self.detail)
        self.views.addWidget(self.table)
        layout.addWidget(self.views, 1)
        self.refresh_owners()
        self.busy = False
        self._switch()

    def _weeks(self, year, code):
        self.month.blockSignals(True)
        self.month.clear()
        for value in periods.thursdays(year):
            self.month.addItem(jalali.fmt_ymd(year, *divmod(value, 100)), value)
        if code and code <= 12:
            self.month.addItem(periods.label(year, code), code)
        self.month.setCurrentIndex(max(0, self.month.findData(code)))
        self.month.blockSignals(False)

    def switch_view(self, index):
        if index == 0:
            self.detail.refresh(max(0, self.table.currentRow()))
        else:
            self.table.setCurrentCell(max(0, self.detail.listing.currentRow()), 0)
            self.table.horizontalScrollBar().setValue(0)
        self.views.setCurrentIndex(index)

    def values(self):
        if self.kind == 2:
            return self.table.values()
        return [[self.table.item(r, c).text() for c in range(4, 11)]
                for r in range(self.table.rowCount())]

    def report(self):
        _, year, month = self.loaded
        revision, _ = service.load(self.db, *self.loaded)
        draft = self.dirty or not revision or revision != self.revision
        signed = () if draft else service.review_numbers(self.db, *self.loaded, revision)
        end_read_transaction(self.db)
        period = periods.label(year, month)
        if self.kind == 2:
            rows = tuple((n, *v) for n, v in enumerate(self.values(), 1) if any(v))
            return Report(periods.RESTORE, period, self.owner.currentText(), (),
                          ("ردیف", *periods.HEADERS), rows, draft, signed, restore=True)
        rows = tuple(tuple(base) + tuple(values) for base, values in
                     zip(self.active_items, self.values()))
        title = "بایگانی پایش ماهانه" if 1 <= month <= 12 else self.template["title"]
        return Report(title, period, self.owner.currentText(),
                      tuple(e.text() for e in self.info), self.template["headers"], rows,
                      draft, signed)

    def open_report(self):
        if not self.loaded:
            return
        try:
            if self.dirty:
                choice = QMessageBox.question(self, "گزارش پیش‌نویس",
                    "تغییرات ذخیره و برای تأیید ناظر ارسال شوند؟ با انتخاب خیر، گزارش پیش‌نویس باز می‌شود.",
                    QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
                if choice == QMessageBox.Cancel:
                    return
                if choice == QMessageBox.Yes:
                    self.save()
                    if self.dirty:
                        return
            dialog = ChecklistReportDialog(self, self.report())
            dialog.exec()
            dialog.deleteLater()
        except AccessDenied:
            self.db.rollback()
            self.denied.emit()
        except Exception:
            self.db.rollback()
            log.exception("Checklist report failed")
            QMessageBox.warning(self, "خطا", "تهیه گزارش ممکن نشد.")

    def refresh_owners(self):
        old = self.owner.currentData()
        people = master.list_items(self.db, "OPERATOR")
        self.owner.blockSignals(True)
        self.owner.clear()
        if principal(self.db).is_admin:
            self.owner.addItem("مدیر", None)
        for person in people:
            self.owner.addItem(person.title, person.id)
        pos = self.owner.findData(old)
        if old is not None and pos < 0 and self.loaded:
            self.owner.addItem("کارشناس حذف‌شده", old)
            pos = self.owner.count() - 1
        self.owner.setCurrentIndex(max(0, pos))
        self.owner.blockSignals(False)
        end_read_transaction(self.db)

    def _switch(self, *_, requested=None):
        if self.busy:
            return

        if self.dirty and QMessageBox.question(
                self, "تغییر دوره", "تغییرات ذخیره نشده‌اند. از آن‌ها صرف‌نظر شود؟",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            self._restore_selection()
            return
        try:
            if requested:
                self.busy = True
                self.year.setCurrentIndex(self.year.findData(requested[0]))
                if self.kind == 0:
                    self._weeks(*requested)
                self.month.setCurrentIndex(self.month.findData(requested[1]))
                self.busy = False
            elif self.kind == 0 and self.loaded and self.year.currentData() != self.loaded[1]:
                self._weeks(self.year.currentData(), None)
            target = tuple(c.currentData() for c in self.selectors)
            revision, data = service.load(self.db, *target)
            end_read_transaction(self.db)
        except AccessDenied:
            self.db.rollback()
            self.setEnabled(False)
            self.denied.emit()
            return
        except Exception:
            self.db.rollback()
            self._restore_selection()
            log.exception("Checklist load failed")
            QMessageBox.warning(self, "خطا", "بازخوانی فرم ممکن نشد.")
            return
        self.busy = True
        self.loaded, self.revision = target, revision
        if self.kind == 2:
            self.table.populate(target[1], target[2], data)
            self.busy = self.dirty = False
            self._status()
            return True
        self.active_items = self.template["items"]
        if self.kind == 0:
            self.active_items = weekly_items(target[2], data)
            if not data and target[2] >= 100:
                data = service.weekly_defaults(*target[1:])
        rows = data["rows"] if data else [
            ["منطبق" if self.kind == 1 else ""] + [""] * 6 for _ in self.active_items]
        for field, value in zip(self.info, data["info"] if data else [""] * 4):
            field.setText(value)
        for r, values in enumerate(rows):
            for c, value in enumerate(values, 4):
                self.table.item(r, c).setText(value)
        if self.kind == 0:
            archived = target[2] <= 12
            self.title_band.setText("بایگانی پایش ماهانه" if archived else self.template["title"])
            self.note_band.setText("این گزارش مربوط به دورهٔ ماهانهٔ قبلی است." if archived else self.template["note"])
            self.save_button.setEnabled(not archived or bool(revision))
            for r, item in enumerate(self.active_items):
                self.detail.listing.item(r, 1).setText(item[1])
                for c in range(1, 4):
                    self.table.item(r, c).setText(item[c])
            self.info[-1].setReadOnly(not archived)
            if target[2] >= 100:
                self.info[-1].setText(jalali.fmt_ymd(target[1], *divmod(target[2], 100)))
        self.table.resizeRowsToContents()
        self.table.setCurrentCell(0, 0)
        self.detail.refresh(0)
        self.busy = False
        self.dirty = False
        self._status()
        return True

    def delete_report(self):
        if not self.loaded or not self.revision:
            QMessageBox.information(self, "حذف گزارش", "برای این دوره گزارشی ذخیره نشده است.")
            return
        _, year, month = self.loaded
        period = periods.label(year, month)
        if QMessageBox.question(self, "حذف گزارش اتاق سرور",
                f"کل گزارش {self.owner.currentText()} برای {period}، تغییرات ذخیره‌نشده و تأییدهای آن حذف شوند؟",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            service.delete(self.db, *self.loaded, self.revision)
        except AccessDenied:
            self.denied.emit()
            return
        except master.ValidationError as exc:
            QMessageBox.warning(self, "حذف نشد", str(exc))
            return
        except Exception:
            log.exception("Checklist delete failed")
            QMessageBox.warning(self, "خطا", "حذف گزارش ممکن نشد.")
            return
        self.dirty = False
        self._switch()

    def _restore_selection(self):
        if self.loaded:
            self.busy = True
            if self.kind == 0:
                self._weeks(*self.loaded[1:])
            for combo, value in zip(self.selectors, self.loaded):
                combo.setCurrentIndex(combo.findData(value))
            self.busy = False

    def _changed(self, *_):
        if self.busy:
            return
        self.dirty = True
        self._status()

    def _status(self):
        total = self.table.rowCount()
        count = sum(bool(row[4 if self.kind == 2 else 0].strip()) for row in self.values())
        state = "ذخیره نشده" if self.dirty else ("ذخیره شده" if self.revision else "فرم جدید")
        self.status.setText(f"{count} از {total} نتیجه  |  {state}")

    def save(self):
        if not self.loaded:
            return
        try:
            data = {"info": [e.text() for e in self.info], "rows": self.values()}
            self.revision = service.save(self.db, *self.loaded, self.revision, data)
            self.dirty = False
            self._status()
        except AccessDenied:
            self.denied.emit()
        except master.ValidationError as exc:
            QMessageBox.warning(self, "ذخیره نشد", str(exc))
        except Exception:
            log.exception("Checklist save failed")
            QMessageBox.warning(self, "خطا", "ذخیره فرم ممکن نشد.")


class ChecklistPage(QWidget):
    denied = Signal()

    def __init__(self, db):
        super().__init__()
        layout_page = QVBoxLayout(self)
        layout_page.setContentsMargins(6, 4, 6, 4)
        self.tabs = QTabWidget()
        self.tabText = self.tabs.tabText
        self.count = self.tabs.count
        self.setCurrentIndex = self.tabs.setCurrentIndex
        self.forms = []
        for index in range(2):
            form = PeriodForm(db, index)
            form.denied.connect(self.denied)
            self.forms.append(form)
            self.tabs.addTab(form, SHEETS[index]["name"])
        self.restore = PeriodForm(db, 2)
        self.restore.denied.connect(self.denied)
        self.tabs.addTab(self.restore, periods.RESTORE)
        guide = SHEETS[2]
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.addWidget(band(guide["title"], True))
        grid = SheetGrid(len(guide["items"]), 2)
        grid.horizontalHeader().hide()
        grid.setColumnWidth(0, 235)
        grid.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for r, (title, text) in enumerate(guide["items"]):
            grid.put(r, 0, title)
            grid.put(r, 1, text)
            grid.item(r, 0).setBackground(QColor("#D9EAF7"))
        layout.addWidget(grid, 1)
        self.tabs.addTab(content, guide["name"])
        self.mode = StableComboBox()
        self.mode.addItems(["نمای فرم", "نمای جدول اکسل"])
        self.mode.setMinimumWidth(155)
        bar = QHBoxLayout()
        bar.addWidget(self.mode)
        self.history_button = QPushButton("سوابق و چاپ گروهی")
        self.tabs.currentChanged.connect(lambda i: self.history_button.setText(
            "سوابق و چاپ گروهی" if i == 0 else "سوابق و ویرایش"))
        self.history_button.clicked.connect(self.history)
        bar.addWidget(self.history_button)
        bar.addStretch()
        self.delete_button = QPushButton("حذف گزارش این دوره")
        set_variant(self.delete_button, "danger")
        self.delete_button.clicked.connect(lambda: self.tabs.currentWidget().delete_report())
        self.tabs.currentChanged.connect(lambda i: self.delete_button.setVisible(0 <= i < 3))
        self.tabs.currentChanged.connect(lambda i: self.history_button.setVisible(0 <= i < 3))
        self.tabs.currentChanged.connect(lambda i: self.mode.setVisible(0 <= i < 2))
        bar.addWidget(self.delete_button)
        layout_page.addLayout(bar)
        layout_page.addWidget(self.tabs, 1)
        for form in self.forms:
            self.mode.currentIndexChanged.connect(form.switch_view)
        if getattr(sys, "frozen", False) and Path(sys.executable).with_name("checklist-grid.flag").exists():
            self.mode.setCurrentIndex(1)

    def history(self):
        form = self.tabs.currentWidget()
        try:
            records = service.history(form.db, form.owner.currentData())
            end_read_transaction(form.db)
        except AccessDenied:
            form.db.rollback()
            self.denied.emit()
            return
        records = [(y, p) for y, p in records if
                   (2 if p in periods.QUARTERS else 0 if p else 1) == form.kind]
        if not records:
            QMessageBox.information(self, "سوابق", "برای این مالک گزارشی ذخیره نشده است.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("سوابق • " + form.owner.currentText())
        dialog.resize(510, 410)
        layout = QVBoxLayout(dialog)
        items = QListWidget()
        items.addItems([periods.label(*record) for record in records])
        items.setCurrentRow(records.index(form.loaded[1:]) if form.loaded[1:] in records else 0)
        layout.addWidget(items)
        single_buttons = []
        if form.kind == 0:
            dialog.resize(720, 550)
            items.setSelectionMode(QAbstractItemView.MultiSelection)
            items.clearSelection()
            indices = [i for i, (_, code) in enumerate(records) if code >= 100]
            tools = QHBoxLayout()
            select_all = QPushButton("انتخاب همه پنجشنبه‌ها")
            tools.addWidget(select_all)
            outputs = []
            for title, action in (("پیش‌نمایش", "preview"), ("چاپ انتخاب‌ها", "print"), ("PDF گروهی", "pdf")):
                button = QPushButton(title)
                button.clicked.connect(lambda _, a=action: weekly_output(
                    dialog, form, [records[i] for i in indices if items.item(i).isSelected()], a))
                outputs.append(button)
                tools.addWidget(button)
            layout.addLayout(tools)
            count = QLabel()
            layout.addWidget(count)

            def sync_selection():
                selected = len(items.selectedItems())
                weeks = sum(items.item(i).isSelected() for i in indices)
                items.blockSignals(True)
                for i in range(items.count()):
                    item = items.item(i)
                    item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Checked if item.isSelected() else Qt.Unchecked)
                items.blockSignals(False)
                count.setText(f"{weeks} پنجشنبه انتخاب شده • چاپ گروهی فقط از گزارش‌های هفتگی ذخیره‌شده است.")
                select_all.setText("لغو انتخاب همه" if weeks == len(indices) and weeks else "انتخاب همه پنجشنبه‌ها")
                for button in outputs:
                    button.setEnabled(weeks > 0 and weeks == selected)
                for button in single_buttons:
                    button.setEnabled(selected == 1)

            def toggle_all():
                clear = all(items.item(i).isSelected() for i in indices)
                items.blockSignals(True)
                items.clearSelection()
                if not clear:
                    for i in indices:
                        items.item(i).setSelected(True)
                items.blockSignals(False)
                sync_selection()

            select_all.clicked.connect(toggle_all)
            items.itemSelectionChanged.connect(sync_selection)
        bar = QHBoxLayout()
        for code, text in enumerate(("انتخاب و ویرایش", "گزارش و چاپ", "حذف دوره"), 1):
            button = QPushButton(text)
            single_buttons.append(button)
            button.clicked.connect(lambda _, action=code: dialog.done(action))
            if code == 3:
                set_variant(button, "danger")
            bar.addWidget(button)
        layout.addLayout(bar)
        if form.kind == 0:
            sync_selection()
        else:
            items.itemDoubleClicked.connect(dialog.accept)
        action = dialog.exec()
        selected = items.selectedItems()
        index = items.row(selected[0]) if len(selected) == 1 else items.currentRow()
        dialog.deleteLater()
        if action and index >= 0 and form._switch(requested=records[index]):
            if action == 2:
                form.open_report()
            elif action == 3:
                form.delete_report()
